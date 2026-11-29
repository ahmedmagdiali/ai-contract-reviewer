import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AiProviderMode(enum.StrEnum):
    # The deployment's provider and key (OPENAI_API_KEY).
    SYSTEM = "system"
    # api.openai.com with the user's own key.
    OPENAI = "openai"
    # Any OpenAI-compatible endpoint (Ollama, LM Studio, vLLM, OpenRouter, …).
    CUSTOM = "custom"


class UserAiSettings(Base):
    """Per-account AI provider choice. No row means SYSTEM."""

    __tablename__ = "user_ai_settings"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    mode: Mapped[AiProviderMode] = mapped_column(
        Enum(AiProviderMode, name="ai_provider_mode", values_callable=lambda e: [m.value for m in e])
    )
    # Fernet-encrypted (app/core/crypto.py). Never returned by the API.
    api_key_encrypted: Mapped[str | None] = mapped_column(Text)
    # Last characters of the key, shown so users can tell which key is stored.
    api_key_hint: Mapped[str | None] = mapped_column(String(8))
    base_url: Mapped[str | None] = mapped_column(String(500))
    model: Mapped[str | None] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
