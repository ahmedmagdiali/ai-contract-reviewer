"""Passwordless authentication with one-time codes sent by email.

Flow: the client requests a code for an email address (sign-in or registration), the user
types the 6-digit code from the email, and verifying it starts a session. Registration and
email verification are the same step: an account is created only once the address is proven.

Anti-abuse rules:
- Request endpoints answer identically whether or not an account exists, and email is sent in
  a background task, so neither the response nor its timing reveals registered addresses.
- Per address: one code every `login_code_resend_seconds`, at most `login_code_max_per_hour`
  per hour; a new code invalidates the previous one.
- Per code: at most `login_code_max_attempts` wrong guesses, then it is locked.
- Per client IP: request and failed-verification limits (in-process).
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, AuthenticationError, PermissionDeniedError, TooManyRequestsError
from app.core.security import generate_login_code, generate_token, hash_login_code, hash_token, tokens_match
from app.models.login_code import LoginCode, LoginCodePurpose
from app.models.user import User, UserSession
from app.repositories.login_codes import LoginCodeRepository
from app.repositories.users import SessionRepository, UserRepository
from app.schemas.auth import CodeSentResponse, RegisterCodeRequest
from app.services.email.sender import OutgoingEmail
from app.services.email.templates import login_code_email
from app.services.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)

# Codes are kept a day for rate limiting and auditing, then removed on the next request.
_CODE_RETENTION = timedelta(days=1)


class InvalidCodeError(AppError):
    code = "invalid_code"


@dataclass(frozen=True)
class IssuedSession:
    user: User
    token: str
    expires_at: datetime


@dataclass(frozen=True)
class AuthRateLimiters:
    code_requests: RateLimiter
    failed_verifications: RateLimiter


class AuthService:
    def __init__(self, db: Session, settings: Settings, limiters: AuthRateLimiters) -> None:
        self.db = db
        self.settings = settings
        self.limiters = limiters
        self.users = UserRepository(db)
        self.sessions = SessionRepository(db)
        self.codes = LoginCodeRepository(db)

    # Requesting codes ----------------------------------------------------------------------

    def request_login_code(self, email: str, client_ip: str) -> tuple[CodeSentResponse, OutgoingEmail | None]:
        """Returns the response and the email to send (None when nothing should be sent)."""
        self._count_code_request(client_ip)
        email = email.lower()
        user = self.users.get_by_email(email)
        message = None
        if user and user.is_active:
            message = self._issue_code(email, LoginCodePurpose.LOGIN, locale=user.preferred_locale)
        self.db.commit()
        return self._code_sent_response(), message

    def request_registration_code(
        self, data: RegisterCodeRequest, client_ip: str
    ) -> tuple[CodeSentResponse, OutgoingEmail | None]:
        if not self.settings.allow_registration:
            # Same answer for every address, so a closed sign-up cannot be used to find accounts.
            raise PermissionDeniedError("New registrations are closed.", code="registration_closed")
        self._count_code_request(client_ip)
        email = data.email.lower()
        user = self.users.get_by_email(email)
        if user:
            # Already registered: send a sign-in code instead of revealing that the account exists.
            message = (
                self._issue_code(email, LoginCodePurpose.LOGIN, locale=user.preferred_locale)
                if user.is_active
                else None
            )
        else:
            message = self._issue_code(
                email,
                LoginCodePurpose.REGISTER,
                locale=data.preferred_locale,
                full_name=data.full_name,
            )
        self.db.commit()
        return self._code_sent_response(), message

    # Verifying codes -----------------------------------------------------------------------

    def verify_code(self, email: str, code: str, client_ip: str, user_agent: str | None) -> IssuedSession:
        self._check_ip_limit(self.limiters.failed_verifications, client_ip)
        email = email.lower()
        now = datetime.now(UTC)
        if self.codes.failed_attempts_since(email, now - timedelta(days=1)) >= self.settings.login_code_max_failed_per_day:
            # Same error as a wrong code: the lock must not reveal anything about the address.
            self.limiters.failed_verifications.record(client_ip)
            logger.warning("login_code_address_locked")
            raise InvalidCodeError("The code is incorrect or has expired. Request a new code and try again.")
        pending = self.codes.latest_active_for_update(email, now)
        expected = hash_login_code(self.settings.secret_key.get_secret_value(), email, code)

        if pending is None or not tokens_match(pending.code_hash, expected):
            if pending is not None:
                pending.failed_attempts += 1
                if pending.failed_attempts >= self.settings.login_code_max_attempts:
                    pending.consumed_at = now
            self.db.commit()
            self.limiters.failed_verifications.record(client_ip)
            logger.info("login_code_rejected")
            # One error for wrong, expired, locked and never-requested codes.
            raise InvalidCodeError("The code is incorrect or has expired. Request a new code and try again.")

        pending.consumed_at = now
        user = self.users.get_by_email(email)
        if user is None and pending.purpose is LoginCodePurpose.REGISTER:
            user = self._create_user(pending, now)
        if user is None or not user.is_active:
            self.db.commit()
            raise InvalidCodeError("The code is incorrect or has expired. Request a new code and try again.")

        if user.email_verified_at is None:
            user.email_verified_at = now
        issued = self._issue_session(user, user_agent)
        self.db.commit()
        logger.info("login_succeeded", extra={"user_id": str(user.id), "purpose": pending.purpose.value})
        return issued

    # Sessions ------------------------------------------------------------------------------

    def logout(self, token: str | None) -> None:
        if not token:
            return
        session = self.sessions.get_active_by_token_hash(hash_token(token), datetime.now(UTC))
        if session:
            self.sessions.revoke(session.id, datetime.now(UTC))
            self.db.commit()

    def authenticate(self, token: str | None) -> User:
        if not token:
            raise AuthenticationError("Authentication required.")
        session = self.sessions.get_active_by_token_hash(hash_token(token), datetime.now(UTC))
        if not session or not session.user.is_active:
            raise AuthenticationError("Your session has expired. Please sign in again.", code="session_expired")
        return session.user

    def update_locale(self, user: User, locale: str) -> User:
        user.preferred_locale = locale
        self.db.commit()
        return user

    # Internals -----------------------------------------------------------------------------

    def _count_code_request(self, client_ip: str) -> None:
        self._check_ip_limit(self.limiters.code_requests, client_ip)
        self.limiters.code_requests.record(client_ip)

    def _check_ip_limit(self, limiter: RateLimiter, client_ip: str) -> None:
        retry_after = limiter.retry_after(client_ip)
        if retry_after is not None:
            raise TooManyRequestsError(
                "Too many attempts. Try again later.", details={"retry_after_seconds": retry_after}
            )

    def _issue_code(
        self, email: str, purpose: LoginCodePurpose, *, locale: str, full_name: str | None = None
    ) -> OutgoingEmail | None:
        """Create a code unless the address is cooling down or over its hourly quota."""
        now = datetime.now(UTC)
        self.codes.delete_for_email_before(email, now - _CODE_RETENTION)

        latest = self.codes.latest(email)
        if latest and (now - latest.created_at).total_seconds() < self.settings.login_code_resend_seconds:
            logger.info("login_code_cooldown")
            return None
        if self.codes.count_since(email, now - timedelta(hours=1)) >= self.settings.login_code_max_per_hour:
            logger.warning("login_code_hourly_limit")
            return None

        self.codes.invalidate_active(email, now)
        code = generate_login_code()
        self.codes.add(
            LoginCode(
                email=email,
                purpose=purpose,
                code_hash=hash_login_code(self.settings.secret_key.get_secret_value(), email, code),
                full_name=full_name,
                preferred_locale=locale,
                expires_at=now + timedelta(minutes=self.settings.login_code_ttl_minutes),
            )
        )
        logger.info("login_code_issued", extra={"purpose": purpose.value})
        return login_code_email(
            to=email,
            code=code,
            locale=locale,
            ttl_minutes=self.settings.login_code_ttl_minutes,
            registering=purpose is LoginCodePurpose.REGISTER,
        )

    def _code_sent_response(self) -> CodeSentResponse:
        return CodeSentResponse(
            expires_in_seconds=self.settings.login_code_ttl_minutes * 60,
            resend_after_seconds=self.settings.login_code_resend_seconds,
        )

    def _create_user(self, pending: LoginCode, now: datetime) -> User:
        user = User(
            email=pending.email,
            full_name=pending.full_name or pending.email.split("@")[0],
            preferred_locale=pending.preferred_locale,
            email_verified_at=now,
        )
        try:
            with self.db.begin_nested():
                self.users.add(user)
        except IntegrityError:
            # Created concurrently by another verification of the same address.
            existing = self.users.get_by_email(pending.email)
            if existing is None:
                raise
            return existing
        logger.info("user_registered", extra={"user_id": str(user.id)})
        return user

    def _issue_session(self, user: User, user_agent: str | None) -> IssuedSession:
        token = generate_token()
        expires_at = datetime.now(UTC) + timedelta(hours=self.settings.session_ttl_hours)
        self.sessions.add(
            UserSession(
                user_id=user.id,
                token_hash=hash_token(token),
                expires_at=expires_at,
                user_agent=(user_agent or "")[:500] or None,
            )
        )
        return IssuedSession(user=user, token=token, expires_at=expires_at)
