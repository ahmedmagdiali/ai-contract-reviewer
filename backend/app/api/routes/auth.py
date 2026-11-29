from fastapi import APIRouter, BackgroundTasks, Request, Response, status

from app.core.config import Settings
from app.core.security import generate_token
from app.dependencies.services import AppSettings, AuthServiceDep, CurrentUser, EmailSenderDep
from app.schemas.auth import (
    CodeSentResponse,
    LoginCodeRequest,
    RegisterCodeRequest,
    UpdateProfileRequest,
    UserRead,
    VerifyCodeRequest,
)
from app.services.auth import IssuedSession
from app.services.email.sender import deliver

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


def _client_ip(request: Request) -> str:
    # Uvicorn resolves X-Forwarded-For from the trusted reverse proxy (--proxy-headers).
    return request.client.host if request.client else "unknown"


@router.post("/login/code", response_model=CodeSentResponse, status_code=status.HTTP_202_ACCEPTED)
def request_login_code(
    data: LoginCodeRequest, request: Request, background: BackgroundTasks, auth: AuthServiceDep, mailer: EmailSenderDep
):
    """Email a sign-in code if an account exists. The response is the same either way."""
    response, message = auth.request_login_code(data.email, _client_ip(request))
    if message:
        background.add_task(deliver, mailer, message)
    return response


@router.post("/register/code", response_model=CodeSentResponse, status_code=status.HTTP_202_ACCEPTED)
def request_registration_code(
    data: RegisterCodeRequest,
    request: Request,
    background: BackgroundTasks,
    auth: AuthServiceDep,
    mailer: EmailSenderDep,
):
    """Email a code that creates the account when verified (or a sign-in code if it already exists)."""
    response, message = auth.request_registration_code(data, _client_ip(request))
    if message:
        background.add_task(deliver, mailer, message)
    return response


@router.post("/verify", response_model=UserRead)
def verify_code(data: VerifyCodeRequest, request: Request, response: Response, auth: AuthServiceDep, settings: AppSettings):
    """Exchange an emailed code for a session (creating the account for registration codes)."""
    issued = auth.verify_code(data.email, data.code, _client_ip(request), request.headers.get("user-agent"))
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
