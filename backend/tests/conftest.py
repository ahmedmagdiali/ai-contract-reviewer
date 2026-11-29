"""Test configuration.

Tests run against a real PostgreSQL database (TEST_DATABASE_URL), migrated with Alembic, so the
migrations themselves are exercised. Tables are truncated between tests.
"""

import os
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
    }
)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import get_engine  # noqa: E402
from app.dependencies.services import get_login_throttle  # noqa: E402
from app.main import create_app  # noqa: E402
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
        connection.execute(text("TRUNCATE contract_pages, contracts, user_sessions, users CASCADE"))
    get_login_throttle.cache_clear()
    for path in Path(_STORAGE_DIR).rglob("*"):
        if path.is_file():
            path.unlink()


@pytest.fixture
def app():
    application = create_app(get_settings())
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
def client(app) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def register(client: TestClient, email: str = "owner@example.com", password: str = "correct-horse-battery") -> dict:
    response = client.post(
        "/api/auth/register", json={"email": email, "password": password, "full_name": "Test Owner"}
    )
    assert response.status_code == 201, response.text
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
