import logging
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text

from app.dependencies.services import AppSettings, DbSession
from app.models.analysis import AnalysisRun, AnalysisStatus

router = APIRouter(tags=["health"])
logger = logging.getLogger(__name__)


@router.get("/health")
def health(db: DbSession) -> JSONResponse:
    """Liveness and database readiness. Used by Docker and the reverse proxy."""
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        logger.exception("health_check_database_failed")
        return JSONResponse(status_code=503, content={"status": "unavailable", "database": "unreachable"})
    return JSONResponse(content={"status": "ok", "database": "ok"})


@router.get("/health/queue")
def queue_health(db: DbSession, settings: AppSettings) -> JSONResponse:
    """503 when analysis jobs are waiting too long, i.e. no worker is processing them.

    Point an uptime monitor here in addition to /api/health; it contains counts only.
    """
    stall_before = datetime.now(UTC) - timedelta(seconds=settings.ai_queue_stall_seconds)
    oldest_queued = db.scalar(select(func.min(AnalysisRun.created_at)).where(AnalysisRun.status == AnalysisStatus.QUEUED))
    queued = db.scalar(select(func.count()).select_from(AnalysisRun).where(AnalysisRun.status == AnalysisStatus.QUEUED))
    stalled = oldest_queued is not None and oldest_queued < stall_before
    body = {"status": "stalled" if stalled else "ok", "queued": queued or 0}
    return JSONResponse(status_code=503 if stalled else 200, content=body)
