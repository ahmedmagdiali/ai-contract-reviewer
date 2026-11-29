"""Background worker for AI analysis jobs.

    python -m app.worker

Jobs are rows in `analysis_runs` (status = queued), claimed with SELECT … FOR UPDATE SKIP LOCKED,
so no Redis/Celery is needed and several workers can run in parallel. A job left "running" by a
crashed worker is marked failed after AI_JOB_TIMEOUT_SECONDS.
"""

import logging
import signal
import time
from datetime import UTC, datetime, timedelta

from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.logging import configure_logging
from app.models.analysis import AnalysisRun, AnalysisStatus
from app.repositories.analysis import AnalysisRepository
from app.services.ai.provider import AIProvider
from app.services.contract_analysis.engine import AnalysisEngine

logger = logging.getLogger("app.worker")


def process_next(provider: AIProvider | None = None) -> bool:
    """Claim and process one queued run. Returns False when the queue is empty."""
    settings = get_settings()
    with get_session_factory()() as db:
        repository = AnalysisRepository(db)
        now = datetime.now(UTC)
        stale = repository.fail_stale_running(now - timedelta(seconds=settings.ai_job_timeout_seconds), now)
        if stale:
            logger.warning("analysis_runs_interrupted", extra={"count": stale})
        run = repository.claim_next_queued()
        if run is None:
            db.commit()
            return False
        run.status = AnalysisStatus.RUNNING
        run.started_at = now
        db.commit()
        run_id = run.id
        logger.info("analysis_started", extra={"run_id": str(run_id), "modules": len(run.modules)})
        try:
            AnalysisEngine(db, settings, provider=provider).process(run)
        except Exception as exc:
            # Roll back first: after a failed flush the session (and `run`) can't be used until then.
            db.rollback()
            logger.error("analysis_crashed", extra={"run_id": str(run_id), "error_type": type(exc).__name__})
            _mark_failed(run_id)
        return True


def _mark_failed(run_id) -> None:
    """Record a crashed run as failed in a fresh session, so it never stays "running"."""
    with get_session_factory()() as db:
        run = db.get(AnalysisRun, run_id)
        if run is not None and run.status == AnalysisStatus.RUNNING:
            run.status = AnalysisStatus.FAILED
            run.error = "The analysis failed unexpectedly. Please try again."
            run.completed_at = datetime.now(UTC)
            db.commit()


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    stopping = False

    def request_stop(*_: object) -> None:
        nonlocal stopping
        stopping = True
        logger.info("worker_stopping")

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    logger.info("worker_started")
    while not stopping:
        try:
            worked = process_next()
        except Exception:
            logger.exception("worker_iteration_failed")
            worked = False
        if not worked:
            time.sleep(settings.worker_poll_seconds)


if __name__ == "__main__":
    main()
