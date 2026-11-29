import uuid

from fastapi import APIRouter, status

from app.dependencies.services import AiSettingsServiceDep, AnalysisServiceDep, CurrentUser
from app.schemas.analysis import (
    AiProviderInfo,
    AiSettingsRead,
    AiSettingsUpdate,
    AiTestResult,
    AnalysisRunRead,
    AnalysisRunSummary,
    StartAnalysisRequest,
)

router = APIRouter(tags=["analysis"])


@router.get("/ai/provider", response_model=AiProviderInfo)
def provider_info(user: CurrentUser, analyses: AnalysisServiceDep):
    """Where this account's contracts would be sent for analysis."""
    return analyses.provider_info(user)


@router.get("/ai/settings", response_model=AiSettingsRead)
def get_ai_settings(user: CurrentUser, ai_settings: AiSettingsServiceDep):
    return ai_settings.read(user)


@router.put("/ai/settings", response_model=AiSettingsRead)
def update_ai_settings(data: AiSettingsUpdate, user: CurrentUser, ai_settings: AiSettingsServiceDep):
    return ai_settings.update(user, data)


@router.post("/ai/settings/test", response_model=AiTestResult)
def test_ai_settings(user: CurrentUser, ai_settings: AiSettingsServiceDep):
    return ai_settings.test(user)


@router.post(
    "/contracts/{contract_id}/analyses", response_model=AnalysisRunSummary, status_code=status.HTTP_202_ACCEPTED
)
def start_analysis(contract_id: uuid.UUID, data: StartAnalysisRequest, user: CurrentUser, analyses: AnalysisServiceDep):
    return analyses.start(user, contract_id, consent=data.consent)


@router.get("/contracts/{contract_id}/analyses", response_model=list[AnalysisRunSummary])
def list_analyses(contract_id: uuid.UUID, user: CurrentUser, analyses: AnalysisServiceDep):
    return analyses.list_for_contract(user, contract_id)


@router.get("/analyses/{run_id}", response_model=AnalysisRunRead)
def get_analysis(run_id: uuid.UUID, user: CurrentUser, analyses: AnalysisServiceDep):
    return analyses.get(user, run_id)
