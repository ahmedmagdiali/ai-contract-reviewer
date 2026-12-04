"""Runs the analysis modules for one queued run (called by the worker)."""

import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.models.analysis import AnalysisResult, AnalysisRun, AnalysisStatus, ModuleStatus
from app.models.contract import Contract
from app.repositories.analysis import AiSettingsRepository
from app.repositories.contracts import ContractRepository
from app.services.ai.pricing import estimate_cost_usd
from app.services.ai.provider import AIProvider, AIProviderError, ProviderConfig
from app.services.ai.resolver import build_provider, matches_consent, resolve_provider_config
from app.services.contract_analysis.consistency import missing_clause_flags
from app.services.contract_analysis.grounding import ground_output
from app.services.contract_analysis.modules import MODULES_BY_NAME, AnalysisModule
from app.services.contract_analysis.prompting import contract_prompt, system_prompt

logger = logging.getLogger(__name__)

# Must match PROVIDER_CHANGED_ERROR in frontend/src/lib/evidence.ts (localised in the UI).
PROVIDER_CHANGED_ERROR = (
    "Your AI provider changed after you started this analysis, so the contract was not sent. "
    "Start a new analysis to use the current provider."
)


_UNSAFE_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_output(node: Any) -> Any:
    """Strip NUL and other control characters from model output.

    PostgreSQL cannot store NUL in text/JSONB (a model emitting one made the whole run fail),
    and control characters have no place in displayed findings.
    """
    if isinstance(node, str):
        return _UNSAFE_CHARS.sub("", node)
    if isinstance(node, list):
        return [sanitize_output(item) for item in node]
    if isinstance(node, dict):
        return {key: sanitize_output(value) for key, value in node.items()}
    return node


@dataclass
class ModuleOutcome:
    module: AnalysisModule
    output: dict[str, Any] | None = None
    error: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cached_input_tokens: int | None = None
    reasoning_tokens: int | None = None
    cost_usd: float | None = None
    duration_ms: int = 0


class AnalysisEngine:
    def __init__(self, db: Session, settings: Settings, provider: AIProvider | None = None) -> None:
        self.db = db
        self.settings = settings
        # Injected in tests; otherwise resolved per run from the owner's settings.
        self.provider_override = provider

    def process(self, run: AnalysisRun) -> None:
        contract = self.db.get(Contract, run.contract_id)
        try:
            if contract is None:
                raise AppError("The contract no longer exists.")
            # Resolved again (custom endpoints are re-validated against SSRF), then held to the
            # destination named in the consent dialog: the contract never goes anywhere else.
            config = resolve_provider_config(self.settings, AiSettingsRepository(self.db).get(run.owner_id))
            if not matches_consent(
                config, mode=run.provider_mode, label=run.provider_label, model=run.model,
                endpoint_hash=run.provider_endpoint_hash,
            ):
                logger.warning("analysis_provider_changed", extra={"run_id": str(run.id), "provider_mode": config.mode})
                raise AppError(PROVIDER_CHANGED_ERROR)
            provider = self.provider_override or build_provider(config, self.settings)
        except AppError as exc:
            self._finish(run, AnalysisStatus.FAILED, error=exc.message)
            return

        pages = ContractRepository(self.db).get_pages(contract.id)
        user_prompt = contract_prompt(contract.title, pages, has_native_pages=contract.has_native_pages)
        page_texts = {page.page_number: page.text for page in pages}
        modules = [MODULES_BY_NAME[name] for name in run.modules if name in MODULES_BY_NAME]
        priced = self._official_api(config)

        def run_module(module: AnalysisModule) -> ModuleOutcome:
            outcome = ModuleOutcome(module=module)
            started = time.perf_counter()
            try:
                generation = provider.generate(
                    system=system_prompt(module.instructions, run.output_language), user=user_prompt, schema=module.schema
                )
                outcome.output = ground_output(
                    sanitize_output(generation.output.model_dump(mode="json")),
                    page_texts,
                    has_native_pages=contract.has_native_pages,
                )
                outcome.input_tokens = generation.input_tokens
                outcome.output_tokens = generation.output_tokens
                outcome.cached_input_tokens = generation.cached_input_tokens
                outcome.reasoning_tokens = generation.reasoning_tokens
                if priced:
                    outcome.cost_usd = estimate_cost_usd(
                        run.model, input_tokens=generation.input_tokens,
                        cached_input_tokens=generation.cached_input_tokens,
                        output_tokens=generation.output_tokens, overrides=self.settings.ai_model_prices,
                    )
            except AIProviderError as exc:
                outcome.error = str(exc)
            except Exception as exc:
                # Type only: exception messages/tracebacks can contain model output or contract text.
                logger.error(
                    "analysis_module_crashed",
                    extra={"run_id": str(run.id), "analysis_module": module.name, "error_type": type(exc).__name__},
                )
                outcome.error = "This part of the analysis failed unexpectedly."
            outcome.duration_ms = int((time.perf_counter() - started) * 1000)
            logger.info(
                "analysis_module_finished",
                extra={
                    "run_id": str(run.id),
                    "analysis_module": module.name,
                    "ok": outcome.error is None,
                    "duration_ms": outcome.duration_ms,
                    "input_tokens": outcome.input_tokens,
                    "output_tokens": outcome.output_tokens,
                    "cached_input_tokens": outcome.cached_input_tokens,
                    "reasoning_tokens": outcome.reasoning_tokens,
                    "cost_usd": outcome.cost_usd,
                },
            )
            return outcome

        # Provider calls run in threads; all database writes stay on this thread's session.
        with ThreadPoolExecutor(max_workers=max(1, self.settings.ai_module_concurrency)) as pool:
            outcomes = list(pool.map(run_module, modules))
        # Checks across modules, once all are grounded (e.g. a "missing" clause the clauses module found).
        missing_clause_flags({outcome.module.name: outcome.output for outcome in outcomes if outcome.output})

        for outcome in outcomes:
            self.db.add(
                AnalysisResult(
                    run_id=run.id,
                    module=outcome.module.name,
                    module_version=outcome.module.version,
                    status=ModuleStatus.FAILED if outcome.error else ModuleStatus.COMPLETED,
                    output=outcome.output,
                    error=outcome.error,
                    input_tokens=outcome.input_tokens,
                    output_tokens=outcome.output_tokens,
                    cached_input_tokens=outcome.cached_input_tokens,
                    reasoning_tokens=outcome.reasoning_tokens,
                    cost_usd=outcome.cost_usd,
                    duration_ms=outcome.duration_ms,
                )
            )

        failed = [outcome for outcome in outcomes if outcome.error]
        if not failed:
            self._finish(run, AnalysisStatus.COMPLETED)
        elif len(failed) == len(outcomes):
            # Every module usually fails for the same reason (bad key, quota): surface it.
            self._finish(run, AnalysisStatus.FAILED, error=failed[0].error)
        else:
            self._finish(run, AnalysisStatus.PARTIAL, error="Some parts of the analysis failed.")

    def _official_api(self, config: ProviderConfig) -> bool:
        """Prices are list prices of the OpenAI API (as for chat); other endpoints have no estimate."""
        if config.fake:
            return False
        return config.mode == "openai" or (config.mode == "system" and not self.settings.openai_base_url)

    def _finish(self, run: AnalysisRun, status: AnalysisStatus, *, error: str | None = None) -> None:
        run.status = status
        run.error = error
        run.completed_at = datetime.now(UTC)
        self.db.commit()
        logger.info("analysis_finished", extra={"run_id": str(run.id), "status": status.value})
