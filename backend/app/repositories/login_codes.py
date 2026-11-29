from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.models.login_code import LoginCode


class LoginCodeRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, code: LoginCode) -> LoginCode:
        self.db.add(code)
        self.db.flush()
        return code

    def latest(self, email: str) -> LoginCode | None:
        return self.db.scalar(
            select(LoginCode).where(LoginCode.email == email).order_by(LoginCode.created_at.desc()).limit(1)
        )

    def latest_active_for_update(self, email: str, now: datetime) -> LoginCode | None:
        """Lock the newest usable code so concurrent verifications cannot both consume it."""
        return self.db.scalar(
            select(LoginCode)
            .where(LoginCode.email == email, LoginCode.consumed_at.is_(None), LoginCode.expires_at > now)
            .order_by(LoginCode.created_at.desc())
            .limit(1)
            .with_for_update()
        )

    def count_since(self, email: str, since: datetime) -> int:
        return self.db.scalar(
            select(func.count()).select_from(LoginCode).where(LoginCode.email == email, LoginCode.created_at > since)
        ) or 0

    def failed_attempts_since(self, email: str, since: datetime) -> int:
        return self.db.scalar(
            select(func.coalesce(func.sum(LoginCode.failed_attempts), 0)).where(
                LoginCode.email == email, LoginCode.created_at > since
            )
        ) or 0

    def invalidate_active(self, email: str, now: datetime) -> None:
        self.db.execute(
            update(LoginCode)
            .where(LoginCode.email == email, LoginCode.consumed_at.is_(None))
            .values(consumed_at=now)
        )

    def delete_for_email_before(self, email: str, cutoff: datetime) -> None:
        self.db.execute(delete(LoginCode).where(LoginCode.email == email, LoginCode.created_at < cutoff))
