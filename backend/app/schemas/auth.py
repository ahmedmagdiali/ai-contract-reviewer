import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Locale = Literal["en", "ar"]


class LoginCodeRequest(BaseModel):
    email: EmailStr


class RegisterCodeRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    preferred_locale: Locale = "en"

    @field_validator("full_name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Full name is required.")
        return value


class VerifyCodeRequest(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")


class CodeSentResponse(BaseModel):
    """Identical whether or not an account exists, so the endpoint cannot be used to find accounts."""

    detail: str = "If the address can receive a code, one has been sent."
    expires_in_seconds: int
    resend_after_seconds: int


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    preferred_locale: Locale
    created_at: datetime


class UpdateProfileRequest(BaseModel):
    preferred_locale: Locale
