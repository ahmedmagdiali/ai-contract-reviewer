from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.models.user import User
from app.services.analysis import AiSettingsService, AnalysisService
from app.services.auth import AuthRateLimiters, AuthService
from app.services.chat import ChatService
from app.services.contracts import ContractService
from app.services.email.sender import EmailSender, get_email_sender
from app.services.rate_limiter import ConcurrencyLimit, DocumentLimits, RateLimiter
from app.services.storage.local import LocalDocumentStorage

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]
EmailSenderDep = Annotated[EmailSender, Depends(get_email_sender)]


@lru_cache
def get_auth_rate_limiters() -> AuthRateLimiters:
    settings = get_settings()
    return AuthRateLimiters(
        code_requests=RateLimiter(settings.auth_ip_max_requests, settings.auth_ip_window_seconds),
        failed_verifications=RateLimiter(settings.auth_ip_max_requests, settings.auth_ip_window_seconds),
    )


@lru_cache
def get_storage() -> LocalDocumentStorage:
    return LocalDocumentStorage(get_settings().storage_dir)


def get_auth_service(
    db: DbSession, settings: AppSettings, limiters: Annotated[AuthRateLimiters, Depends(get_auth_rate_limiters)]
) -> AuthService:
    return AuthService(db, settings, limiters)


@lru_cache
def get_document_limits() -> DocumentLimits:
    settings = get_settings()
    return DocumentLimits(
        reextract=RateLimiter(settings.reextract_max_per_hour, 60 * 60),
        page_images=RateLimiter(settings.page_images_max_per_minute, 60),
        reextract_slots=ConcurrencyLimit(settings.max_concurrent_reextractions),
        render_slots=ConcurrencyLimit(settings.max_concurrent_page_renders),
    )


def get_contract_service(
    db: DbSession,
    settings: AppSettings,
    storage: Annotated[LocalDocumentStorage, Depends(get_storage)],
    limits: Annotated[DocumentLimits, Depends(get_document_limits)],
) -> ContractService:
    return ContractService(db, settings, storage, limits)


def get_analysis_service(db: DbSession, settings: AppSettings) -> AnalysisService:
    return AnalysisService(db, settings)


@lru_cache
def get_ai_test_limiter() -> RateLimiter:
    # Each connection test makes the server call a user-chosen URL; keep it occasional.
    return RateLimiter(max_events=10, window_seconds=15 * 60)


def get_ai_settings_service(
    db: DbSession, settings: AppSettings, test_limiter: Annotated[RateLimiter, Depends(get_ai_test_limiter)]
) -> AiSettingsService:
    return AiSettingsService(db, settings, test_limiter)


def get_chat_service(db: DbSession, settings: AppSettings) -> ChatService:
    return ChatService(db, settings)


ChatServiceDep = Annotated[ChatService, Depends(get_chat_service)]
AnalysisServiceDep = Annotated[AnalysisService, Depends(get_analysis_service)]
AiSettingsServiceDep = Annotated[AiSettingsService, Depends(get_ai_settings_service)]
AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
ContractServiceDep = Annotated[ContractService, Depends(get_contract_service)]


def get_current_user(request: Request, auth: AuthServiceDep, settings: AppSettings) -> User:
    return auth.authenticate(request.cookies.get(settings.session_cookie_name))


CurrentUser = Annotated[User, Depends(get_current_user)]
