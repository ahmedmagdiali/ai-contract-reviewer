import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import BodySizeLimitMiddleware, CsrfMiddleware, RequestContextMiddleware

# Multipart framing and the optional title field add a little on top of the file itself.
_MULTIPART_OVERHEAD_BYTES = 64 * 1024


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )
    register_exception_handlers(app)
    app.include_router(api_router)

    # Middleware runs outermost-last: RequestContext wraps everything.
    app.add_middleware(CsrfMiddleware, settings=settings)
    app.add_middleware(
        BodySizeLimitMiddleware, max_bytes=settings.max_upload_size_bytes + _MULTIPART_OVERHEAD_BYTES
    )
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID"],
        )
    app.add_middleware(RequestContextMiddleware)

    logging.getLogger(__name__).info("app_started", extra={"environment": settings.environment})
    return app


app = create_app()
