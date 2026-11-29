import logging
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.requests import cookie_parser
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings
from app.core.logging import request_id_var
from app.core.security import tokens_match

logger = logging.getLogger("app.request")

_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",
}


class RequestContextMiddleware:
    """Assigns a request id, logs one line per request and adds security headers.

    Only method, path, status and duration are logged; never bodies or query strings.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope["headers"]).get(b"x-request-id", b"").decode("latin-1")
        request_id = incoming if 0 < len(incoming) <= 64 and incoming.isascii() else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = time.perf_counter()
        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                for name, value in _SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            logger.info(
                "request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            request_id_var.reset(token)


class CsrfMiddleware:
    """Double-submit-cookie CSRF protection for cookie-authenticated requests.

    State-changing requests that carry a session cookie must send an `X-CSRF-Token` header equal
    to the (JavaScript-readable) CSRF cookie. Requests without a session cookie (login,
    registration) are unaffected, and SameSite=Lax cookies already block most cross-site sends.
    """

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in _UNSAFE_METHODS:
            cookies = _parse_cookies(scope)
            if self.settings.session_cookie_name in cookies:
                cookie_token = cookies.get(self.settings.csrf_cookie_name, "")
                header_token = dict(scope["headers"]).get(b"x-csrf-token", b"").decode("latin-1")
                if not cookie_token or not header_token or not tokens_match(cookie_token, header_token):
                    response = JSONResponse(
                        status_code=403,
                        content={"error": {"code": "csrf_failed", "message": "Invalid CSRF token.", "details": None}},
                    )
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)


class BodySizeLimitMiddleware:
    """Rejects requests whose declared Content-Length exceeds the limit before reading the body.

    The upload service enforces the exact limit while streaming; this is a cheap early guard.
    The reverse proxy should enforce the same limit for chunked requests.
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            length = dict(scope["headers"]).get(b"content-length")
            if length is not None and length.isdigit() and int(length) > self.max_bytes:
                response = JSONResponse(
                    status_code=413,
                    content={"error": {"code": "file_too_large", "message": "Request body too large.", "details": None}},
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


def _parse_cookies(scope: Scope) -> dict[str, str]:
    return cookie_parser(dict(scope["headers"]).get(b"cookie", b"").decode("latin-1"))
