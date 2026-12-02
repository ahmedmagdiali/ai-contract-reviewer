import uuid
from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, selectinload

from app.models.ai_settings import UserAiSettings
from app.models.analysis import AnalysisRun, AnalysisStatus

ACTIVE_STATUSES = (AnalysisStatus.QUEUED, AnalysisStatus.RUNNING)


class AnalysisRepository:
    """Every read is scoped to an owner, like contracts."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, run: AnalysisRun) -> AnalysisRun:
        self.db.add(run)
        self.db.flush()
        return run

    def get_for_owner(self, run_id: uuid.UUID, owner_id: uuid.UUID) -> AnalysisRun | None:
        return self.db.scalar(
            select(AnalysisRun)
            .where(AnalysisRun.id == run_id, AnalysisRun.owner_id == owner_id)
            .options(selectinload(AnalysisRun.results))
        )

    def list_for_contract(self, contract_id: uuid.UUID, owner_id: uuid.UUID) -> list[AnalysisRun]:
        return list(
            self.db.scalars(
                select(AnalysisRun)
                .where(AnalysisRun.contract_id == contract_id, AnalysisRun.owner_id == owner_id)
                .order_by(AnalysisRun.created_at.desc())
            ).all()
        )

    def latest_finished_for_contract(self, contract_id: uuid.UUID, owner_id: uuid.UUID) -> AnalysisRun | None:
        """Newest run that produced results (completed or partial), with its results."""
        return self.db.scalar(
            select(AnalysisRun)
            .where(
                AnalysisRun.contract_id == contract_id,
                AnalysisRun.owner_id == owner_id,
                AnalysisRun.status.in_((AnalysisStatus.COMPLETED, AnalysisStatus.PARTIAL)),
            )
            .order_by(AnalysisRun.created_at.desc())
            .limit(1)
            .options(selectinload(AnalysisRun.results))
        )

    def has_active_run(self, contract_id: uuid.UUID) -> bool:
        return (
            self.db.scalar(
                select(func.count())
                .select_from(AnalysisRun)
                .where(AnalysisRun.contract_id == contract_id, AnalysisRun.status.in_(ACTIVE_STATUSES))
            )
            or 0
        ) > 0

    def count_since(self, owner_id: uuid.UUID, since: datetime) -> int:
        return (
            self.db.scalar(
                select(func.count())
                .select_from(AnalysisRun)
                .where(AnalysisRun.owner_id == owner_id, AnalysisRun.created_at > since)
            )
            or 0
        )

    def count_system_runs_since(self, since: datetime) -> int:
        return (
            self.db.scalar(
                select(func.count())
                .select_from(AnalysisRun)
                .where(AnalysisRun.provider_mode == "system", AnalysisRun.created_at > since)
            )
            or 0
        )

    # Worker queries --------------------------------------------------------------------------

    def claim_next_queued(self) -> AnalysisRun | None:
        """Lock the oldest queued run; SKIP LOCKED lets several workers run safely."""
        return self.db.scalar(
            select(AnalysisRun)
            .where(AnalysisRun.status == AnalysisStatus.QUEUED)
            .order_by(AnalysisRun.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )

    def fail_stale_running(self, started_before: datetime, now: datetime) -> int:
        result = self.db.execute(
            update(AnalysisRun)
            .where(AnalysisRun.status == AnalysisStatus.RUNNING, AnalysisRun.started_at < started_before)
            .values(
                status=AnalysisStatus.FAILED,
                error="The analysis was interrupted. Please start it again.",
                completed_at=now,
            )
        )
        return result.rowcount or 0


class AiSettingsRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, user_id: uuid.UUID) -> UserAiSettings | None:
        return self.db.get(UserAiSettings, user_id)

    def save(self, settings: UserAiSettings) -> UserAiSettings:
        merged = self.db.merge(settings)
        self.db.flush()
        return merged
