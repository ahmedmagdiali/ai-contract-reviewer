import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.services.email.sender import SmtpEmailSender, deliver
from app.services.email.templates import login_code_email


def test_login_email_contains_code_in_both_languages():
    english = login_code_email(to="a@example.com", code="042917", locale="en", ttl_minutes=10, registering=False)
    arabic = login_code_email(to="a@example.com", code="042917", locale="ar", ttl_minutes=10, registering=True)
    assert english.subject.startswith("042917")
    assert "042917" in english.text and "042917" in english.html
    assert 'dir="rtl"' in arabic.html and "042917" in arabic.text


def test_smtp_message_headers():
    settings = Settings(mail_from_address="lea@example.org", mail_from_name="Contract Reviewer")
    message = login_code_email(to="b@example.com", code="123456", locale="en", ttl_minutes=10, registering=False)
    mime = SmtpEmailSender(settings)._build(message)
    assert mime["From"] == "Contract Reviewer <lea@example.org>"
    assert mime["To"] == "b@example.com"
    assert mime.is_multipart()


def test_deliver_swallows_and_logs_failures(caplog):
    class Broken:
        def send(self, message):
            raise ConnectionError("smtp down")

    message = login_code_email(to="c@example.com", code="999999", locale="en", ttl_minutes=10, registering=False)
    deliver(Broken(), message)
    assert "email_send_failed" in caplog.text
    assert "999999" not in caplog.text


def test_production_requires_real_secret_and_smtp():
    with pytest.raises(ValidationError):
        Settings(environment="production")
    Settings(
        environment="production",
        secret_key="x" * 40,
        email_backend="smtp",
        smtp_host="smtp.example.org",
        mail_from_address="noreply@example.org",
        ai_system_provider="openai",
    )
