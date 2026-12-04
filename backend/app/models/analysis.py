import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _values(enum_cls: type[enum.Enum]) -> list[str]:
    return [member.value for member in enum_cls]


class AnalysisStatus(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    # Some modules failed; the others have results.
    PARTIAL = "partial"
    FAILED = "failed"


class ModuleStatus(enum.StrEnum):
    COMPLETED = "completed"
    FAILED = "failed"


class AnalysisRun(Base):
    """One AI review of a contract. Doubles as the job queue row for the worker."""

    __tablename__ = "analysis_runs"
    __table_args__ = (Index("ix_analysis_runs_status_created_at", "status", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    contract_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("contracts.id", ondelete="CASCADE"), index=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[AnalysisStatus] = mapped_column(
        Enum(AnalysisStatus, name="analysis_status", values_callable=_values),
        default=AnalysisStatus.QUEUED,
        server_default=AnalysisStatus.QUEUED.value,
    )
    # Snapshot of where the contract was sent (never the key), shown with the results.
    provider_mode: Mapped[str] = mapped_column(String(16))
    provider_label: Mapped[str] = mapped_column(String(300))
    model: Mapped[str] = mapped_column(String(200))
    # resolver.endpoint_fingerprint at consent time; null on runs queued before migration 0006.
    provider_endpoint_hash: Mapped[str | None] = mapped_column(String(64))
    output_language: Mapped[str] = mapped_column(String(8))
    modules: Mapped[list[str]] = mapped_column(JSONB)
    # Safe, user-facing reason. Never contains document content.
    error: Mapped[str | None] = mapped_column(String(500))
    # When the user confirmed that the contract may be sent to the named provider.
    consented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    results: Mapped[list["AnalysisResult"]] = relationship(
        back_populates="run", cascade="all, delete-orphan", passive_deletes=True, order_by="AnalysisResult.module"
    )


class AnalysisResult(Base):
    __tablename__ = "analysis_results"
    __table_args__ = (UniqueConstraint("run_id", "module", name="uq_analysis_results_run_module"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"))
    module: Mapped[str] = mapped_column(String(50))
    module_version: Mapped[int] = mapped_column(Integer)
    status: Mapped[ModuleStatus] = mapped_column(Enum(ModuleStatus, name="analysis_module_status", values_callable=_values))
    # Validated module output plus server-side source verification flags.
    output: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(String(500))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    # Reported by some providers only; None means unknown (migration 0007).
    cached_input_tokens: Mapped[int | None] = mapped_column(Integer)
    reasoning_tokens: Mapped[int | None] = mapped_column(Integer)
    # Estimate at OpenAI API list prices (pricing.py); None for other endpoints and unknown models.
    cost_usd: Mapped[float | None] = mapped_column(Numeric(12, 6, asdecimal=False))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    run: Mapped[AnalysisRun] = relationship(back_populates="results")
