from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, loaded from environment variables (and `.env` in development)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "AI Contract Reviewer"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://contracts:contracts@localhost:5432/contracts"

    # Comma-separated list of origins allowed to call the API with credentials.
    # In the default deployment the frontend and API share one origin, so this is only
    # needed when they are served from different hosts.
    cors_origins: list[str] = Field(default_factory=list)

    # Sessions
    session_cookie_name: str = "acr_session"
    csrf_cookie_name: str = "acr_csrf"
    session_ttl_hours: int = 24 * 7
    # Secure cookies require HTTPS. Must be true in production.
    cookie_secure: bool = False

    # Login throttling (per process): max failed attempts per window.
    login_max_failed_attempts: int = 5
    login_failure_window_seconds: int = 15 * 60

    # File storage
    storage_dir: Path = Path("./storage")
    max_upload_size_mb: int = 20
    max_pdf_pages: int = 500
    # Upper bound on the total uncompressed size of a DOCX archive (zip-bomb guard).
    max_docx_uncompressed_mb: int = 200

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
