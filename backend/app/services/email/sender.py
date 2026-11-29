"""Outgoing email.

Senders are synchronous and are called from background tasks after the HTTP response is sent,
so a slow SMTP server never delays a request and response timing does not reveal whether an
email was sent.
"""

import logging
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage as MimeMessage
from email.utils import formataddr, make_msgid
from functools import lru_cache
from typing import Protocol

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OutgoingEmail:
    to: str
    subject: str
    text: str
    html: str


class EmailSender(Protocol):
    def send(self, message: OutgoingEmail) -> None: ...


class SmtpEmailSender:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def _build(self, message: OutgoingEmail) -> MimeMessage:
        mime = MimeMessage()
        mime["From"] = formataddr((self.settings.mail_from_name, self.settings.mail_from_address))
        mime["To"] = message.to
        mime["Subject"] = message.subject
        mime["Message-ID"] = make_msgid(domain=self.settings.mail_from_address.rpartition("@")[2] or None)
        mime.set_content(message.text)
        mime.add_alternative(message.html, subtype="html")
        return mime

    def _connect(self) -> smtplib.SMTP:
        s = self.settings
        context = ssl.create_default_context()
        if s.smtp_security == "ssl":
            return smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds, context=context)
        client = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=s.smtp_timeout_seconds)
        client.starttls(context=context)
        return client

    def send(self, message: OutgoingEmail) -> None:
        with self._connect() as client:
            if self.settings.smtp_username:
                client.login(self.settings.smtp_username, self.settings.smtp_password.get_secret_value())
            client.send_message(self._build(message))


class ConsoleEmailSender:
    """Development only: writes emails (including codes) to the log instead of sending them."""

    def send(self, message: OutgoingEmail) -> None:
        logger.warning("console_email", extra={"to": message.to, "subject": message.subject, "body": message.text})


def deliver(sender: EmailSender, message: OutgoingEmail) -> None:
    """Background-task entry point: send and log the outcome without the message content."""
    try:
        sender.send(message)
    except Exception as exc:
        logger.error("email_send_failed", extra={"error_type": type(exc).__name__})
    else:
        logger.info("email_sent")


@lru_cache
def get_email_sender() -> EmailSender:
    settings = get_settings()
    if settings.email_backend == "smtp":
        return SmtpEmailSender(settings)
    return ConsoleEmailSender()
