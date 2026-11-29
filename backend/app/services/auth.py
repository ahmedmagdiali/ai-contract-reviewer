import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AuthenticationError, ConflictError, TooManyRequestsError
from app.core.security import generate_token, hash_password, hash_token, password_needs_rehash, verify_password
from app.models.user import User, UserSession
from app.repositories.users import SessionRepository, UserRepository
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services.login_throttle import LoginThrottle

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IssuedSession:
    user: User
    token: str
    expires_at: datetime


class AuthService:
    def __init__(self, db: Session, settings: Settings, throttle: LoginThrottle) -> None:
        self.db = db
        self.settings = settings
        self.throttle = throttle
        self.users = UserRepository(db)
        self.sessions = SessionRepository(db)

    def register(self, data: RegisterRequest, user_agent: str | None) -> IssuedSession:
        email = data.email.lower()
        if self.users.get_by_email(email):
            raise ConflictError("An account with this email already exists.", code="email_taken")
        user = User(
            email=email,
            full_name=data.full_name,
            password_hash=hash_password(data.password),
            preferred_locale=data.preferred_locale,
        )
        try:
            self.users.add(user)
        except IntegrityError:
            # Two concurrent registrations for the same email.
            self.db.rollback()
            raise ConflictError("An account with this email already exists.", code="email_taken") from None
        issued = self._issue_session(user, user_agent)
        self.db.commit()
        logger.info("user_registered", extra={"user_id": str(user.id)})
        return issued

    def login(self, data: LoginRequest, client_ip: str, user_agent: str | None) -> IssuedSession:
        email = data.email.lower()
        throttle_key = f"{client_ip}|{email}"
        retry_after = self.throttle.retry_after(throttle_key)
        if retry_after is not None:
            raise TooManyRequestsError(
                "Too many failed login attempts. Try again later.", details={"retry_after_seconds": retry_after}
            )

        user = self.users.get_by_email(email)
        # verify_password runs even when the user does not exist, so timing does not reveal accounts.
        if not verify_password(data.password, user.password_hash if user else None) or not user or not user.is_active:
            self.throttle.record_failure(throttle_key)
            logger.info("login_failed")
            raise AuthenticationError("Incorrect email or password.", code="invalid_credentials")

        self.throttle.reset(throttle_key)
        if password_needs_rehash(user.password_hash):
            user.password_hash = hash_password(data.password)
        issued = self._issue_session(user, user_agent)
        self.db.commit()
        logger.info("login_succeeded", extra={"user_id": str(user.id)})
        return issued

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
