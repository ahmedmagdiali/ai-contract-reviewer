"""Test configuration.

Tests run against a real PostgreSQL database (TEST_DATABASE_URL), migrated with Alembic, so the
migrations themselves are exercised. Tables are truncated between tests.
"""

import os
import re
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://contracts:contracts@localhost:5432/contracts_test"
)
_STORAGE_DIR = tempfile.mkdtemp(prefix="acr-test-storage-")

# Settings are read from the environment at first use, so configure it before importing the app.
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": TEST_DATABASE_URL,
        "STORAGE_DIR": _STORAGE_DIR,
        "LOG_LEVEL": "WARNING",
        "COOKIE_SECURE": "false",
        "EMAIL_BACKEND": "console",
        "AI_SYSTEM_PROVIDER": "fake",
        "OPENAI_API_KEY": "",
        "AI_ALLOW_PRIVATE_ENDPOINTS": "false",
    }
)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import get_engine  # noqa: E402
from app.dependencies.services import get_ai_test_limiter, get_auth_rate_limiters, get_document_limits  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.email.sender import OutgoingEmail, get_email_sender  # noqa: E402
from tests import documents  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> Iterator[None]:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def clean_state() -> Iterator[None]:
    yield
    with get_engine().begin() as connection:
        connection.execute(text("TRUNCATE chat_messages, chat_conversations, analysis_results, analysis_runs, user_ai_settings, login_codes, contract_pages, contracts, user_sessions, users CASCADE"))
    get_auth_rate_limiters.cache_clear()
    get_ai_test_limiter.cache_clear()
    get_document_limits.cache_clear()
    outbox.clear()
    for path in Path(_STORAGE_DIR).rglob("*"):
        if path.is_file():
            path.unlink()


class FakeEmailSender:
    def __init__(self) -> None:
        self.sent: list[OutgoingEmail] = []

    def send(self, message: OutgoingEmail) -> None:
        self.sent.append(message)

    def clear(self) -> None:
        self.sent.clear()

    def last_code_for(self, email: str) -> str:
        message = next(m for m in reversed(self.sent) if m.to == email.lower())
        return re.search(r"^(\d{6})$", message.text, re.MULTILINE).group(1)


outbox = FakeEmailSender()


@pytest.fixture
def mailbox() -> FakeEmailSender:
    return outbox


@pytest.fixture
def app():
    application = create_app(get_settings())
    application.dependency_overrides[get_email_sender] = lambda: outbox
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
def client(app) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def register(client: TestClient, email: str = "owner@example.com", full_name: str = "Test Owner") -> dict:
    """Create an account through the real code flow and leave the client signed in."""
    requested = client.post("/api/auth/register/code", json={"email": email, "full_name": full_name})
    assert requested.status_code == 202, requested.text
    response = client.post("/api/auth/verify", json={"email": email, "code": outbox.last_code_for(email)})
    assert response.status_code == 200, response.text
    return response.json()


def csrf_headers(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get(get_settings().csrf_cookie_name) or ""}


def upload(client: TestClient, filename: str, content: bytes, title: str | None = None):
    data = {"title": title} if title is not None else {}
    return client.post(
        "/api/contracts",
        files={"file": (filename, content, "application/octet-stream")},
        data=data,
        headers=csrf_headers(client),
    )


@pytest.fixture
def authed_client(client: TestClient) -> TestClient:
    register(client)
    return client


@pytest.fixture
def sample_pdf() -> bytes:
    return documents.make_pdf(["Page one: The Supplier shall deliver goods.", "Page two: Payment within 30 days."])


@pytest.fixture
def sample_docx() -> bytes:
    return documents.make_docx()


@pytest.fixture
def storage_dir() -> Path:
    return Path(_STORAGE_DIR)
