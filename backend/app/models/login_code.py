import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class LoginCodePurpose(enum.StrEnum):
    LOGIN = "login"
    # Creates the account on successful verification, from the details stored on the code.
    REGISTER = "register"


class LoginCode(Base):
    """A one-time code emailed to an address. Only its keyed hash is stored."""

    __tablename__ = "login_codes"
    __table_args__ = (Index("ix_login_codes_email_created_at", "email", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320))
    purpose: Mapped[LoginCodePurpose] = mapped_column(
        Enum(LoginCodePurpose, name="login_code_purpose", values_callable=lambda e: [m.value for m in e])
    )
    code_hash: Mapped[str] = mapped_column(String(64))
    # Registration details, applied when the code is verified.
    full_name: Mapped[str | None] = mapped_column(String(200))
    preferred_locale: Mapped[str] = mapped_column(String(8), default="en", server_default="en")
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set when the code is used, replaced by a newer code, or locked after too many attempts.
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
