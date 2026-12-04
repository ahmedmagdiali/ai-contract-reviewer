import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.crypto import encrypt_secret
from app.core.errors import AppError, ConflictError, NotFoundError, TooManyRequestsError
from app.models.ai_settings import AiProviderMode, UserAiSettings
from app.models.analysis import AnalysisRun, AnalysisStatus
from app.models.contract import ExtractionStatus
from app.models.user import User
from app.repositories.analysis import AiSettingsRepository, AnalysisRepository
from app.repositories.contracts import ContractRepository
from app.schemas.analysis import AiProviderInfo, AiSettingsRead, AiSettingsUpdate, AiTestResult, ConnectionProbe
from app.services.ai.endpoint_safety import validate_endpoint
from app.services.ai.provider import AIProviderError
from app.services.ai.resolver import AiNotConfiguredError, build_provider, endpoint_fingerprint, resolve_provider_config
from app.services.contract_analysis.modules import MODULE_NAMES
from app.services.contract_analysis.prompting import contract_length
from app.services.contract_analysis.staleness import analysis_is_stale
from app.services.document_processing.extraction import MIN_MEANINGFUL_CHARACTERS
from app.services.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)


class AnalysisService:
    def __init__(self, db: Session, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.runs = AnalysisRepository(db)
        self.contracts = ContractRepository(db)
        self.ai_settings = AiSettingsRepository(db)

    def provider_info(self, owner: User) -> AiProviderInfo:
        user_settings = self.ai_settings.get(owner.id)
        mode = user_settings.mode if user_settings else AiProviderMode.SYSTEM
        try:
            config = resolve_provider_config(self.settings, user_settings)
        except AppError as exc:
            return AiProviderInfo(available=False, mode=mode, label=None, model=None, reason=exc.message)
        # New chats on the default provider may use a different model (AI_CHAT_MODEL).
        chat_model = self.settings.ai_chat_model if config.mode == "system" and not config.fake and self.settings.ai_chat_model else config.model
        return AiProviderInfo(available=True, mode=mode, label=config.label, model=config.model, chat_model=chat_model)

    def start(self, owner: User, contract_id: uuid.UUID, *, consent: bool) -> AnalysisRun:
        contract = self.contracts.get_for_owner(contract_id, owner.id)
        if contract is None:
            raise NotFoundError("Contract not found.")
        if not consent:
            raise AppError("Confirm that the contract may be sent to the AI provider.", code="consent_required")
        if contract.extraction_status is not ExtractionStatus.COMPLETED:
            raise AppError("This contract has no extracted text to analyse.", code="no_text_to_analyze")
        pages = self.contracts.get_pages(contract.id)
        if contract_length(pages) > self.settings.ai_max_input_chars:
            raise AppError("This contract is too long to analyse in one pass.", code="contract_too_long")
        if self.runs.has_active_run(contract.id):
            raise ConflictError("An analysis of this contract is already in progress.", code="analysis_in_progress")
        since = datetime.now(UTC) - timedelta(days=1)
        if self.runs.count_since(owner.id, since) >= self.settings.ai_max_runs_per_user_per_day:
            raise TooManyRequestsError("Daily analysis limit reached. Try again tomorrow.", code="analysis_limit")

        config = resolve_provider_config(self.settings, self.ai_settings.get(owner.id))
        if config.mode == AiProviderMode.SYSTEM.value and (
            self.runs.count_system_runs_since(since) >= self.settings.ai_system_max_runs_per_day
        ):
            logger.warning("ai_system_daily_budget_reached")
            raise TooManyRequestsError(
                "The server's daily AI analysis limit has been reached. Try again tomorrow, "
                "or use your own AI provider in Settings.",
                code="ai_daily_budget",
            )
        run = self.runs.add(
            AnalysisRun(
                contract_id=contract.id,
                owner_id=owner.id,
                status=AnalysisStatus.QUEUED,
                provider_mode=config.mode,
                provider_label=config.label,
                model=config.model,
                provider_endpoint_hash=endpoint_fingerprint(config),
                output_language=owner.preferred_locale,
                modules=list(MODULE_NAMES),
                consented_at=datetime.now(UTC),
            )
        )
        self.db.commit()
        logger.info(
            "analysis_queued",
            extra={"run_id": str(run.id), "contract_id": str(contract.id), "provider_mode": config.mode},
        )
        return run

    def list_for_contract(self, owner: User, contract_id: uuid.UUID) -> list[AnalysisRun]:
        contract = self.contracts.get_for_owner(contract_id, owner.id)
        if contract is None:
            raise NotFoundError("Contract not found.")
        runs = self.runs.list_for_contract(contract_id, owner.id)
        for run in runs:
            run.stale = analysis_is_stale(run, contract)  # response-only attribute, never stored
        return runs

    def get(self, owner: User, run_id: uuid.UUID) -> AnalysisRun:
        run = self.runs.get_for_owner(run_id, owner.id)
        if run is None:
            raise NotFoundError("Analysis not found.")
        contract = self.contracts.get_for_owner(run.contract_id, owner.id)
        run.stale = contract is not None and analysis_is_stale(run, contract)
        run.pages_without_text = (
            self.contracts.pages_without_text(contract.id, MIN_MEANINGFUL_CHARACTERS)
            if contract is not None and run.started_at is not None and not run.stale
            else None
        )
        return run


class AiSettingsService:
    def __init__(self, db: Session, settings: Settings, test_limiter: RateLimiter | None = None) -> None:
        self.db = db
        self.settings = settings
        self.repository = AiSettingsRepository(db)
        self.test_limiter = test_limiter

    def read(self, owner: User) -> AiSettingsRead:
        stored = self.repository.get(owner.id)
        return AiSettingsRead(
            mode=stored.mode if stored else AiProviderMode.SYSTEM,
            model=stored.model if stored else None,
            base_url=stored.base_url if stored else None,
            has_api_key=bool(stored and stored.api_key_encrypted),
            api_key_hint=stored.api_key_hint if stored else None,
            system_available=self.settings.system_ai_available,
            system_model=self.settings.ai_model if self.settings.ai_system_provider == "openai" else "fake",
            private_endpoints_allowed=self.settings.private_ai_endpoints_allowed,
        )

    def update(self, owner: User, data: AiSettingsUpdate) -> AiSettingsRead:
        stored = self.repository.get(owner.id) or UserAiSettings(user_id=owner.id)
        stored.mode = data.mode
        stored.model = (data.model or "").strip() or None

        if data.mode is AiProviderMode.CUSTOM:
            if not data.base_url or not stored.model:
                raise AppError("A custom provider needs an endpoint URL and a model name.", code="invalid_ai_settings")
            stored.base_url = validate_endpoint(data.base_url, allow_private=self.settings.private_ai_endpoints_allowed)
        else:
            stored.base_url = None

        if data.api_key is not None:
            key = data.api_key.strip()
            stored.api_key_encrypted = encrypt_secret(key) if key else None
            stored.api_key_hint = key[-4:] if len(key) >= 8 else None
        if data.mode is AiProviderMode.OPENAI and not stored.api_key_encrypted:
            raise AppError("Enter your OpenAI API key.", code="invalid_ai_settings")

        self.repository.save(stored)
        self.db.commit()
        logger.info("ai_settings_updated", extra={"user_id": str(owner.id), "mode": data.mode.value})
        return self.read(owner)

    def test(self, owner: User) -> AiTestResult:
        """Send a tiny prompt (no contract data) to the configured provider."""
        if self.test_limiter is not None:
            key = str(owner.id)
            if self.test_limiter.retry_after(key) is not None:
                raise TooManyRequestsError("Too many connection tests. Try again in a few minutes.")
            self.test_limiter.record(key)
        try:
            config = resolve_provider_config(self.settings, self.repository.get(owner.id))
        except AiNotConfiguredError as exc:
            return AiTestResult(ok=False, label=None, model=None, message=exc.message)
        except AppError as exc:
            return AiTestResult(ok=False, label=None, model=None, message=exc.message)
        try:
            build_provider(config, self.settings).generate(
                system='Reply with {"status": "ok"}.', user="Connection test.", schema=ConnectionProbe
            )
        except AIProviderError as exc:
            return AiTestResult(ok=False, label=config.label, model=config.model, message=str(exc))
        return AiTestResult(ok=True, label=config.label, model=config.model, message=None)
