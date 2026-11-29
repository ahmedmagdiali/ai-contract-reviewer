from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.core.config import get_settings
from app.core.database import get_engine
from tests.conftest import csrf_headers, register

settings = get_settings()
INVALID = "invalid_code"


def request_login(client, email):
    return client.post("/api/auth/login/code", json={"email": email})


def verify(client, email, code):
    return client.post("/api/auth/verify", json={"email": email, "code": code})


def age_codes(seconds: int) -> None:
    """Move every code's creation time into the past (to get past the resend cooldown)."""
    with get_engine().begin() as connection:
        connection.execute(
            text("UPDATE login_codes SET created_at = created_at - make_interval(secs => :s)"), {"s": seconds}
        )


# Registration ---------------------------------------------------------------------------------


def test_registration_creates_verified_account_only_after_code(client, mailbox):
    response = client.post(
        "/api/auth/register/code",
        json={"email": "New.User@Example.com", "full_name": "  Sara   Ahmed ", "preferred_locale": "ar"},
    )
    assert response.status_code == 202
    assert response.json()["resend_after_seconds"] == settings.login_code_resend_seconds
    assert client.get("/api/auth/me").status_code == 401

    [message] = mailbox.sent
    assert message.to == "new.user@example.com"
    assert "تأكيد بريدك" in message.text  # Arabic template for an Arabic registration

    user = verify(client, "new.user@example.com", mailbox.last_code_for("new.user@example.com"))
    assert user.status_code == 200
    body = user.json()
    assert body["email"] == "new.user@example.com"
    assert body["full_name"] == "Sara Ahmed"
    assert body["preferred_locale"] == "ar"
    assert client.get("/api/auth/me").json()["id"] == body["id"]


def test_registering_existing_email_sends_sign_in_code_without_revealing_account(client, mailbox):
    register(client, email="taken@example.com")
    client.cookies.clear()
    mailbox.clear()
    age_codes(3600)

    response = client.post("/api/auth/register/code", json={"email": "TAKEN@example.com", "full_name": "Someone Else"})
    assert response.status_code == 202
    assert "Use this code to sign in" in mailbox.sent[-1].text

    signed_in = verify(client, "taken@example.com", mailbox.last_code_for("taken@example.com"))
    assert signed_in.json()["full_name"] == "Test Owner"  # the original account, unchanged


def test_session_cookie_is_http_only_and_lax(client, mailbox):
    client.post("/api/auth/register/code", json={"email": "a@example.com", "full_name": "A"})
    response = verify(client, "a@example.com", mailbox.last_code_for("a@example.com"))
    cookie_headers = response.headers.get_list("set-cookie")
    session_cookie = next(h for h in cookie_headers if h.startswith(settings.session_cookie_name))
    csrf_cookie = next(h for h in cookie_headers if h.startswith(settings.csrf_cookie_name))
    assert "HttpOnly" in session_cookie
    assert "samesite=lax" in session_cookie.lower()
    assert "HttpOnly" not in csrf_cookie


# Sign-in ---------------------------------------------------------------------------------------


def test_login_with_code_and_logout(client, mailbox):
    register(client, email="login@example.com")
    client.cookies.clear()
    age_codes(3600)

    assert request_login(client, "LOGIN@example.com").status_code == 202
    response = verify(client, "login@example.com", mailbox.last_code_for("login@example.com"))
    assert response.status_code == 200
    assert client.get("/api/auth/me").status_code == 200

    session_token = client.cookies.get(settings.session_cookie_name)
    assert client.post("/api/auth/logout", headers=csrf_headers(client)).status_code == 204
    assert client.get("/api/auth/me").status_code == 401

    # A revoked token stays revoked even if a client keeps sending it.
    client.cookies.set(settings.session_cookie_name, session_token)
    assert client.get("/api/auth/me").status_code == 401


def test_unknown_email_gets_same_response_and_no_email(client, mailbox):
    register(client, email="known@example.com")
    client.cookies.clear()
    age_codes(3600)
    mailbox.clear()

    known = request_login(client, "known@example.com")
    unknown = request_login(client, "nobody@example.com")
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert [m.to for m in mailbox.sent] == ["known@example.com"]
    assert verify(client, "nobody@example.com", "123456").json()["error"]["code"] == INVALID


def test_code_is_single_use(client, mailbox):
    register(client, email="once@example.com")
    client.cookies.clear()
    age_codes(3600)
    request_login(client, "once@example.com")
    code = mailbox.last_code_for("once@example.com")
    assert verify(client, "once@example.com", code).status_code == 200
    client.cookies.clear()
    assert verify(client, "once@example.com", code).json()["error"]["code"] == INVALID


def test_code_is_bound_to_its_email(client, mailbox):
    register(client, email="first@example.com")
    client.cookies.clear()
    register(client, email="second@example.com")
    client.cookies.clear()
    age_codes(3600)
    request_login(client, "first@example.com")
    code = mailbox.last_code_for("first@example.com")
    assert verify(client, "second@example.com", code).json()["error"]["code"] == INVALID


def test_expired_code_is_rejected(client, mailbox):
    register(client, email="late@example.com")
    client.cookies.clear()
    age_codes(3600)
    request_login(client, "late@example.com")
    code = mailbox.last_code_for("late@example.com")
    with get_engine().begin() as connection:
        connection.execute(text("UPDATE login_codes SET expires_at = :t"), {"t": datetime.now(UTC) - timedelta(seconds=1)})
    assert verify(client, "late@example.com", code).json()["error"]["code"] == INVALID


def test_code_locks_after_too_many_wrong_guesses(client, mailbox):
    register(client, email="guess@example.com")
    client.cookies.clear()
    age_codes(3600)
    request_login(client, "guess@example.com")
    code = mailbox.last_code_for("guess@example.com")
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(settings.login_code_max_attempts):
        assert verify(client, "guess@example.com", wrong).status_code == 400
    # Even the right code no longer works once the code is locked.
    assert verify(client, "guess@example.com", code).json()["error"]["code"] == INVALID


def test_new_code_replaces_previous_one(client, mailbox):
    register(client, email="resend@example.com")
    client.cookies.clear()
    age_codes(3600)
    request_login(client, "resend@example.com")
    first = mailbox.last_code_for("resend@example.com")
    age_codes(settings.login_code_resend_seconds + 1)
    request_login(client, "resend@example.com")
    second = mailbox.last_code_for("resend@example.com")
    if first != second:
        assert verify(client, "resend@example.com", first).status_code == 400
    assert verify(client, "resend@example.com", second).status_code == 200


def test_resend_cooldown(client, mailbox):
    register(client, email="spam@example.com")
    client.cookies.clear()
    age_codes(3600)
    mailbox.clear()

    request_login(client, "spam@example.com")
    request_login(client, "spam@example.com")  # within cooldown: accepted but not sent
    assert len(mailbox.sent) == 1



def test_hourly_limit_without_aging(client, mailbox, app):
    from app.core.config import Settings

    app.dependency_overrides[get_settings] = lambda: Settings(login_code_resend_seconds=0, login_code_max_per_hour=2)
    mailbox.clear()
    for _ in range(4):
        client.post("/api/auth/register/code", json={"email": "quota@example.com", "full_name": "Q"})
    assert len(mailbox.sent) == 2


def test_code_requests_are_rate_limited_per_ip(client):
    for _ in range(settings.auth_ip_max_requests):
        assert request_login(client, "nobody@example.com").status_code == 202
    blocked = request_login(client, "nobody@example.com")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["details"]["retry_after_seconds"] > 0


def test_failed_verifications_are_rate_limited_per_ip(client):
    for _ in range(settings.auth_ip_max_requests):
        assert verify(client, "nobody@example.com", "123456").status_code == 400
    assert verify(client, "nobody@example.com", "123456").status_code == 429


def test_verify_rejects_malformed_code(client):
    assert verify(client, "a@example.com", "12ab56").status_code == 422
    assert verify(client, "a@example.com", "1234567").status_code == 422


def test_codes_are_stored_hashed(client, mailbox):
    client.post("/api/auth/register/code", json={"email": "hash@example.com", "full_name": "H"})
    code = mailbox.last_code_for("hash@example.com")
    with get_engine().connect() as connection:
        stored = connection.execute(text("SELECT code_hash FROM login_codes")).scalar_one()
    assert code not in stored and len(stored) == 64


# Sessions and profile -------------------------------------------------------------------------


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
