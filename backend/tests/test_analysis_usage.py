"""Analysis records cached and reasoning tokens and an estimated cost per module (P5-08, AR-07)."""

import uuid

import pytest
from sqlalchemy import select

from app.core.database import get_session_factory
from app.models.analysis import AnalysisResult
from app.services.ai.fake_provider import FakeProvider
from app.services.ai.pricing import estimate_cost_usd
from app.services.ai.provider import Generation
from app.worker import process_next
from tests.test_analysis import start, uploaded
from tests.test_analysis_consent import put_settings, settings, use


class Metered(FakeProvider):
    """The fake provider, reporting fixed usage like the OpenAI API does."""

    def __init__(self, *, cached: int | None = 600, reasoning: int | None = 50) -> None:
        super().__init__()
        self.cached, self.reasoning = cached, reasoning

    def generate(self, **kwargs) -> Generation:
        generation = super().generate(**kwargs)
        return Generation(
            output=generation.output, input_tokens=1000, output_tokens=200,
            cached_input_tokens=self.cached, reasoning_tokens=self.reasoning,
        )


def results(run_id: str) -> list[AnalysisResult]:
    with get_session_factory()() as db:
        return list(db.scalars(select(AnalysisResult).where(AnalysisResult.run_id == uuid.UUID(run_id))))


def openai_default(**overrides):
    return settings(ai_system_provider="openai", openai_api_key="sk-test-0000000000000000", ai_model="gpt-5-mini", **overrides)


def test_usage_and_cost_are_stored_for_the_openai_api(app, authed_client, monkeypatch):
    use(app, monkeypatch, openai_default())
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    process_next(provider=Metered())

    stored = results(run_id)
    expected = estimate_cost_usd("gpt-5-mini", input_tokens=1000, cached_input_tokens=600, output_tokens=200)
    assert len(stored) == 7 and expected is not None
    for result in stored:
        assert (result.input_tokens, result.output_tokens) == (1000, 200)
        assert (result.cached_input_tokens, result.reasoning_tokens) == (600, 50)
        assert result.cost_usd == pytest.approx(expected)


def test_unknown_usage_is_stored_as_null_not_zero(app, authed_client, monkeypatch):
    use(app, monkeypatch, openai_default())
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    process_next(provider=Metered(cached=None, reasoning=None))

    for result in results(run_id):
        assert result.cached_input_tokens is None and result.reasoning_tokens is None
        assert result.cost_usd is not None  # cached tokens unknown: priced as uncached input


def test_no_cost_estimate_for_other_endpoints(app, authed_client, monkeypatch):
    use(app, monkeypatch, openai_default(openai_base_url="https://gateway.example.com/v1"))
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    process_next(provider=Metered())
    assert all(result.cost_usd is None and result.cached_input_tokens == 600 for result in results(run_id))


def test_no_cost_estimate_for_custom_endpoints(app, authed_client, monkeypatch):
    use(app, monkeypatch, settings(ai_allow_private_endpoints=True))
    put_settings(authed_client, mode="custom", base_url="http://localhost:11434/v1", model="gpt-5-mini")
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    process_next(provider=Metered())
    assert all(result.cost_usd is None for result in results(run_id))


def test_no_cost_estimate_for_the_development_provider(authed_client):
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    process_next(provider=FakeProvider())
    assert all(result.cost_usd is None and result.input_tokens for result in results(run_id))
