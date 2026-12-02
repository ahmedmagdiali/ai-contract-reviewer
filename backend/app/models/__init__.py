"""Importing this package registers every model on `Base.metadata` (used by Alembic)."""

from app.models.ai_settings import AiProviderMode, UserAiSettings
from app.models.analysis import AnalysisResult, AnalysisRun, AnalysisStatus, ModuleStatus
from app.models.chat import ChatConversation, ChatMessage, ChatMessageStatus, ChatRole
from app.models.contract import Contract, ContractPage, DocumentFormat, ExtractionStatus
from app.models.login_code import LoginCode, LoginCodePurpose
from app.models.user import User, UserSession

__all__ = [
    "AiProviderMode",
    "AnalysisResult",
    "AnalysisRun",
    "AnalysisStatus",
    "ModuleStatus",
    "UserAiSettings",
    "ChatConversation",
    "ChatMessage",
    "ChatMessageStatus",
    "ChatRole",
    "Contract",
    "ContractPage",
    "DocumentFormat",
    "ExtractionStatus",
    "LoginCode",
    "LoginCodePurpose",
    "User",
    "UserSession",
]
