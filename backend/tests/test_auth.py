from app.core.config import get_settings
from tests.conftest import csrf_headers, register

settings = get_settings()


def test_register_creates_user_and_session(client):
    user = register(client, email="New.User@Example.com")
    assert user["email"] == "new.user@example.com"
    assert "password_hash" not in user
    assert client.cookies.get(settings.session_cookie_name)
    assert client.cookies.get(settings.csrf_cookie_name)

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["id"] == user["id"]


def test_session_cookie_is_http_only_and_lax(client):
    response = client.post(
        "/api/auth/register",
        json={"email": "a@example.com", "password": "correct-horse-battery", "full_name": "A"},
    )
    cookie_headers = response.headers.get_list("set-cookie")
    session_cookie = next(h for h in cookie_headers if h.startswith(settings.session_cookie_name))
    csrf_cookie = next(h for h in cookie_headers if h.startswith(settings.csrf_cookie_name))
    assert "HttpOnly" in session_cookie
    assert "samesite=lax" in session_cookie.lower()
    assert "HttpOnly" not in csrf_cookie


def test_register_rejects_duplicate_email_case_insensitively(client):
    register(client, email="dup@example.com")
    client.cookies.clear()
    response = client.post(
        "/api/auth/register",
        json={"email": "DUP@example.com", "password": "correct-horse-battery", "full_name": "Other"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_taken"


def test_register_rejects_short_password_without_echoing_input(client):
    response = client.post(
        "/api/auth/register", json={"email": "s@example.com", "password": "Pw1!xyz", "full_name": "S"}
    )
    assert response.status_code == 422
    assert "Pw1!xyz" not in response.text


def test_login_and_logout(client):
    register(client, email="login@example.com")
    client.cookies.clear()

    bad = client.post("/api/auth/login", json={"email": "login@example.com", "password": "wrong-password"})
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "invalid_credentials"

    good = client.post("/api/auth/login", json={"email": "LOGIN@example.com", "password": "correct-horse-battery"})
    assert good.status_code == 200
    assert client.get("/api/auth/me").status_code == 200

    session_token = client.cookies.get(settings.session_cookie_name)
    assert client.post("/api/auth/logout", headers=csrf_headers(client)).status_code == 204
    assert client.get("/api/auth/me").status_code == 401

    # A revoked token stays revoked even if a client keeps sending it.
    client.cookies.set(settings.session_cookie_name, session_token)
    assert client.get("/api/auth/me").status_code == 401


def test_unknown_email_gets_same_error_as_wrong_password(client):
    response = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "whatever-123"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"


def test_login_is_throttled_after_repeated_failures(client):
    register(client, email="throttle@example.com")
    client.cookies.clear()
    for _ in range(settings.login_max_failed_attempts):
        assert client.post("/api/auth/login", json={"email": "throttle@example.com", "password": "nope-nope"}).status_code == 401
    blocked = client.post("/api/auth/login", json={"email": "throttle@example.com", "password": "correct-horse-battery"})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["details"]["retry_after_seconds"] > 0


def test_me_requires_authentication(client):
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


def test_forged_session_cookie_is_rejected(client):
    client.cookies.set(settings.session_cookie_name, "forged-token")
    assert client.get("/api/auth/me").status_code == 401


def test_state_changing_request_without_csrf_header_is_rejected(authed_client):
    response = authed_client.patch("/api/auth/me", json={"preferred_locale": "ar"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"

    wrong = authed_client.patch("/api/auth/me", json={"preferred_locale": "ar"}, headers={"X-CSRF-Token": "wrong"})
    assert wrong.status_code == 403


def test_update_locale(authed_client):
    response = authed_client.patch("/api/auth/me", json={"preferred_locale": "ar"}, headers=csrf_headers(authed_client))
    assert response.status_code == 200
    assert response.json()["preferred_locale"] == "ar"
    assert authed_client.get("/api/auth/me").json()["preferred_locale"] == "ar"
