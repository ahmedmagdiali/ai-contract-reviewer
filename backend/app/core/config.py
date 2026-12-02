from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.services.ai.pricing import ModelPrice


_DEV_SECRET_KEY = "development-only-secret-key-do-not-use-in-production"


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
    # NoDecode: read as a plain comma-separated string (pydantic-settings would otherwise expect JSON
    # and refuse to start on "CORS_ORIGINS=" or "https://a,https://b").
    cors_origins: Annotated[list[str], NoDecode] = Field(default_factory=list)

    # Sessions
    session_cookie_name: str = "acr_session"
    csrf_cookie_name: str = "acr_csrf"
    session_ttl_hours: int = 24 * 7
    # Secure cookies require HTTPS. Must be true in production.
    cookie_secure: bool = False

    # Server secret used to key one-time-code hashes. Required (32+ chars) in production.
    secret_key: SecretStr = SecretStr(_DEV_SECRET_KEY)

    # Email one-time login codes
    login_code_ttl_minutes: int = 10
    login_code_max_attempts: int = 5
    login_code_resend_seconds: int = 60
    login_code_max_per_hour: int = 5
    # Wrong guesses allowed per address across all its codes in 24 h (stops guessing across
    # repeatedly requested codes). Exceeding it blocks sign-in for that address until the window passes.
    login_code_max_failed_per_day: int = 15
    # Set false to stop new sign-ups (existing users can still sign in).
    allow_registration: bool = True
    # Per client IP, per process (see app/services/rate_limiter.py).
    auth_ip_max_requests: int = 20
    auth_ip_window_seconds: int = 15 * 60

    # Outgoing email. "console" prints messages to the log and is refused in production.
    email_backend: Literal["smtp", "console"] = "console"
    smtp_host: str = ""
    smtp_port: int = 465
    # "ssl" = implicit TLS (usually port 465), "starttls" = upgrade (usually 587).
    smtp_security: Literal["ssl", "starttls"] = "ssl"
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_timeout_seconds: int = 20
    mail_from_address: str = ""
    mail_from_name: str = "Contract Reviewer"

    # AI analysis
    # System (default) provider used by accounts that don't configure their own.
    # "fake" returns deterministic output built from the contract text (development/tests only).
    ai_system_provider: Literal["openai", "fake"] = "openai"
    openai_api_key: SecretStr = SecretStr("")
    # Optional: point the system provider at an OpenAI-compatible endpoint instead of api.openai.com.
    openai_base_url: str = ""
    ai_model: str = "gpt-5-mini"
    ai_request_timeout_seconds: int = 180
    # Contracts longer than this (in characters, ~4 per token) are rejected for analysis.
    ai_max_input_chars: int = 300_000
    ai_max_runs_per_user_per_day: int = 20
    # Server-wide daily cap on analyses that use the default (operator-paid) provider, so open
    # registration cannot turn into unbounded API spend. 0 disables the default provider.
    ai_system_max_runs_per_day: int = 200
    # Analysis modules run in parallel threads within one job.
    ai_module_concurrency: int = 3
    # Allow user-defined endpoints on private/loopback addresses (e.g. a local Ollama).
    # Unset: allowed outside production, blocked in production (server-side request forgery guard).
    ai_allow_private_endpoints: bool | None = None
    # Seconds a job may stay "running" before the worker marks it as interrupted.
    ai_job_timeout_seconds: int = 15 * 60
    # A queued run older than this means no worker is processing jobs (see /api/health/queue).
    ai_queue_stall_seconds: int = 10 * 60
    worker_poll_seconds: float = 2.0

    # Contract chat
    chat_max_message_chars: int = 2000
    chat_max_user_messages_per_conversation: int = 50
    chat_max_conversations_per_contract: int = 20
    chat_max_user_messages_per_hour: int = 30
    chat_max_messages_per_contract_per_day: int = 100
    # Server-wide daily cap on chat answers billed to the default provider (cost ceiling).
    chat_system_max_messages_per_day: int = 1000
    # Contract text sent per question; longer contracts are narrowed to the most relevant pages.
    chat_context_max_chars: int = 60_000
    # Conversation memory per question: recent turns, trimmed oldest-first to the character budget.
    chat_history_max_messages: int = 12
    chat_history_max_chars: int = 12_000
    chat_request_timeout_seconds: int = 90
    # Model used for new chats on the default provider (empty: AI_MODEL). Existing chats keep the
    # model they were started with, which is the one named in the consent dialog.
    ai_chat_model: str = ""
    # Reasoning effort for chat answers, and for whole-contract reviews (empty: model default).
    # Sent to the OpenAI API only; values a model refuses are replaced by an equivalent or dropped.
    ai_chat_reasoning_effort: str = "low"
    ai_chat_reasoning_effort_complex: str = "low"
    # Output ceiling per answer, reasoning included (0: no limit). A runaway-cost guard, not a
    # length target: answer length is set by the prompt.
    ai_chat_max_output_tokens: int = 8000
    # Stream answers from the provider as they are generated (false: one request, sent at the end).
    ai_chat_streaming: bool = True
    # USD per 1M tokens, merged over app/services/ai/pricing.py defaults (JSON object).
    ai_model_prices: dict[str, ModelPrice] = Field(default_factory=dict)

    # File storage
    storage_dir: Path = Path("./storage")
    max_upload_size_mb: int = 20
    # Per-account quotas (disk exhaustion guard).
    max_storage_per_user_mb: int = 500
    max_uploads_per_user_per_day: int = 50
    max_pdf_pages: int = 500
    # Text extraction runs in a child process with these limits (memory limit enforced on Linux).
    extraction_timeout_seconds: int = 120
    extraction_memory_limit_mb: int = 1536
    # Upper bound on the total uncompressed size of a DOCX archive (zip-bomb guard).
    max_docx_uncompressed_mb: int = 200
    # Expensive document endpoints, per user and per API process (in memory, like the auth limits).
    # Re-extraction runs the isolated extractor inside the request (up to EXTRACTION_TIMEOUT_SECONDS);
    # each page image is a PDF render. The concurrency caps keep them from occupying every worker
    # thread: over the cap, a request is refused with 429 instead of waiting.
    reextract_max_per_hour: int = 10
    page_images_max_per_minute: int = 120
    max_concurrent_reextractions: int = 2
    max_concurrent_page_renders: int = 4

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @model_validator(mode="after")
    def _check_production_settings(self) -> "Settings":
        if self.environment != "production":
            return self
        secret = self.secret_key.get_secret_value()
        if secret == _DEV_SECRET_KEY or len(secret) < 32:
            raise ValueError("SECRET_KEY must be set to a random value of at least 32 characters in production.")
        if self.email_backend != "smtp":
            raise ValueError("EMAIL_BACKEND must be 'smtp' in production.")
        if not (self.smtp_host and self.mail_from_address):
            raise ValueError("SMTP_HOST and MAIL_FROM_ADDRESS are required in production.")
        if self.ai_system_provider == "fake":
            raise ValueError("AI_SYSTEM_PROVIDER=fake is not allowed in production.")
        if not self.cookie_secure:
            raise ValueError("COOKIE_SECURE must be true in production (session cookies over HTTPS only).")
        return self

    @property
    def private_ai_endpoints_allowed(self) -> bool:
        if self.ai_allow_private_endpoints is not None:
            return self.ai_allow_private_endpoints
        return not self.is_production

    @property
    def system_ai_available(self) -> bool:
        return self.ai_system_provider == "fake" or bool(self.openai_api_key.get_secret_value())

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
