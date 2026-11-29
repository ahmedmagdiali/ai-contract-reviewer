from fastapi import APIRouter, Request, Response, status

from app.core.config import Settings
from app.core.security import generate_token
from app.dependencies.services import AppSettings, AuthServiceDep, CurrentUser
from app.schemas.auth import LoginRequest, RegisterRequest, UpdateProfileRequest, UserRead
from app.services.auth import IssuedSession

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_session_cookies(response: Response, issued: IssuedSession, settings: Settings) -> None:
    max_age = settings.session_ttl_hours * 3600
    response.set_cookie(
        settings.session_cookie_name,
        issued.token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    # Readable by the frontend so it can echo it in the X-CSRF-Token header.
    response.set_cookie(
        settings.csrf_cookie_name,
        generate_token(),
        max_age=max_age,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_session_cookies(response: Response, settings: Settings) -> None:
    for name in (settings.session_cookie_name, settings.csrf_cookie_name):
        response.delete_cookie(name, path="/", secure=settings.cookie_secure, samesite="lax")


@router.post("/register", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def register(data: RegisterRequest, request: Request, response: Response, auth: AuthServiceDep, settings: AppSettings):
    issued = auth.register(data, request.headers.get("user-agent"))
    _set_session_cookies(response, issued, settings)
    return issued.user


@router.post("/login", response_model=UserRead)
def login(data: LoginRequest, request: Request, response: Response, auth: AuthServiceDep, settings: AppSettings):
    client_ip = request.client.host if request.client else "unknown"
    issued = auth.login(data, client_ip, request.headers.get("user-agent"))
    _set_session_cookies(response, issued, settings)
    return issued.user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, auth: AuthServiceDep, settings: AppSettings) -> None:
    auth.logout(request.cookies.get(settings.session_cookie_name))
    _clear_session_cookies(response, settings)


@router.get("/me", response_model=UserRead)
def me(user: CurrentUser):
    return user


@router.patch("/me", response_model=UserRead)
def update_me(data: UpdateProfileRequest, user: CurrentUser, auth: AuthServiceDep):
    return auth.update_locale(user, data.preferred_locale)
