"""Limits that keep a public deployment's cost, disk and accounts safe from abuse."""

from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.core.database import get_engine
from tests import documents
from tests.conftest import csrf_headers, register, upload


def override(app, **values):
    app.dependency_overrides[get_settings] = lambda: Settings(ai_system_provider="fake", **values)


def test_storage_quota_per_user(app, authed_client, sample_pdf):
    override(app, max_storage_per_user_mb=0)
    response = upload(authed_client, "a.pdf", sample_pdf)
    assert response.status_code == 403 and response.json()["error"]["code"] == "storage_quota_exceeded"


def test_daily_upload_limit(app, authed_client, sample_pdf):
    override(app, max_uploads_per_user_per_day=1)
    assert upload(authed_client, "a.pdf", sample_pdf).status_code == 201
    second = upload(authed_client, "b.pdf", sample_pdf)
    assert second.status_code == 429 and second.json()["error"]["code"] == "upload_limit"


def test_registration_can_be_closed_without_revealing_accounts(app, client):
    register(client, email="existing@example.com")
    client.cookies.clear()
    override(app, allow_registration=False)
    for email in ("existing@example.com", "new@example.com"):
        response = client.post("/api/auth/register/code", json={"email": email, "full_name": "X"})
        assert response.status_code == 403 and response.json()["error"]["code"] == "registration_closed"
    # Existing users can still sign in.
    assert client.post("/api/auth/login/code", json={"email": "existing@example.com"}).status_code == 202


def test_system_provider_daily_budget_is_global(app, client):
    override(app, ai_system_max_runs_per_day=1)
    register(client, email="first@example.com")
    first = upload(client, "a.pdf", documents.make_pdf(["The Supplier shall deliver the goods on time."])).json()["id"]
    assert client.post(f"/api/contracts/{first}/analyses", json={"consent": True}, headers=csrf_headers(client)).status_code == 202

    client.cookies.clear()
    register(client, email="second@example.com")
    second = upload(client, "b.pdf", documents.make_pdf(["The Client shall pay every invoice promptly."])).json()["id"]
    blocked = client.post(f"/api/contracts/{second}/analyses", json={"consent": True}, headers=csrf_headers(client))
    assert blocked.status_code == 429 and blocked.json()["error"]["code"] == "ai_daily_budget"


def test_failed_guesses_are_capped_per_address_across_codes(app, client, mailbox):
    override(app, login_code_max_failed_per_day=3, login_code_resend_seconds=0, auth_ip_max_requests=1000)
    register(client, email="target@example.com")
    client.cookies.clear()
    with get_engine().begin() as connection:
        connection.execute(text("UPDATE login_codes SET created_at = created_at - interval '2 hours'"))

    # Each new code allows a few guesses, but the address-level cap applies across codes.
    for _ in range(3):
        client.post("/api/auth/login/code", json={"email": "target@example.com"})
        client.post("/api/auth/verify", json={"email": "target@example.com", "code": "000000"})
    client.post("/api/auth/login/code", json={"email": "target@example.com"})
    correct = mailbox.last_code_for("target@example.com")
    locked = client.post("/api/auth/verify", json={"email": "target@example.com", "code": correct})
    assert locked.status_code == 400 and locked.json()["error"]["code"] == "invalid_code"


def test_connection_tests_are_rate_limited(authed_client):
    headers = csrf_headers(authed_client)
    for _ in range(10):
        assert authed_client.post("/api/ai/settings/test", headers=headers).status_code == 200
    assert authed_client.post("/api/ai/settings/test", headers=headers).status_code == 429
