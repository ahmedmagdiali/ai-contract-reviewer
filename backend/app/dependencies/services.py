from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.models.user import User
from app.services.auth import AuthService
from app.services.contracts import ContractService
from app.services.login_throttle import LoginThrottle
from app.services.storage.local import LocalDocumentStorage

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]


@lru_cache
def get_login_throttle() -> LoginThrottle:
    settings = get_settings()
    return LoginThrottle(settings.login_max_failed_attempts, settings.login_failure_window_seconds)


@lru_cache
def get_storage() -> LocalDocumentStorage:
    return LocalDocumentStorage(get_settings().storage_dir)


def get_auth_service(
    db: DbSession, settings: AppSettings, throttle: Annotated[LoginThrottle, Depends(get_login_throttle)]
) -> AuthService:
    return AuthService(db, settings, throttle)


def get_contract_service(
    db: DbSession, settings: AppSettings, storage: Annotated[LocalDocumentStorage, Depends(get_storage)]
) -> ContractService:
    return ContractService(db, settings, storage)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
ContractServiceDep = Annotated[ContractService, Depends(get_contract_service)]


def get_current_user(request: Request, auth: AuthServiceDep, settings: AppSettings) -> User:
    return auth.authenticate(request.cookies.get(settings.session_cookie_name))


CurrentUser = Annotated[User, Depends(get_current_user)]
