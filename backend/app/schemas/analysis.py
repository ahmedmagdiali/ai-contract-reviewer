import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.ai_settings import AiProviderMode
from app.models.analysis import AnalysisStatus, ModuleStatus


class AiProviderInfo(BaseModel):
    """Where a contract would be sent; shown in the consent dialog before any analysis."""

    available: bool
    mode: AiProviderMode
    label: str | None
    model: str | None
    # Model a new chat would use (named in the chat consent dialog).
    chat_model: str | None = None
    reason: str | None = None


class StartAnalysisRequest(BaseModel):
    # The client must send true after showing the user where the contract will be sent.
    consent: bool


class AnalysisRunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    contract_id: uuid.UUID
    status: AnalysisStatus
    provider_mode: str
    provider_label: str
    model: str
    output_language: str
    modules: list[str]
    error: str | None
    created_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    # The contract was extracted again after this analysis read it: its quotes and pages belong to
    # the earlier text (staleness.py). The results stay available as history.
    stale: bool = False


class AnalysisResultRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    module: str
    module_version: int
    status: ModuleStatus
    output: dict[str, Any] | None
    error: str | None


class AnalysisRunRead(AnalysisRunSummary):
    results: list[AnalysisResultRead]
    # Pages of the analysed text that had no readable text and were not analysed. Null when unknown
    # (the run is stale, or hasn't read the contract yet).
    pages_without_text: list[int] | None = None


class AiSettingsRead(BaseModel):
    mode: AiProviderMode
    model: str | None
    base_url: str | None
    has_api_key: bool
    api_key_hint: str | None
    system_available: bool
    system_model: str | None
    private_endpoints_allowed: bool


class AiSettingsUpdate(BaseModel):
    mode: AiProviderMode
    # None keeps the stored key; an empty string removes it.
    api_key: str | None = Field(default=None, max_length=500)
    base_url: str | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, max_length=200)


class AiTestResult(BaseModel):
    ok: bool
    label: str | None
    model: str | None
    message: str | None


class ConnectionProbe(BaseModel):
    """Tiny schema used to check that a provider answers with structured output."""

    model_config = ConfigDict(extra="forbid")
    status: Literal["ok"]
