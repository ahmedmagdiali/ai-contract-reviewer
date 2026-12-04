"""An analysis is only ever sent to the destination named in the consent dialog (AR-04).

The run stores the provider mode, label and model when it is queued; the worker resolves the
account's provider again and refuses, before any AI call, if it no longer matches.
"""

from app.core.config import Settings, get_settings
from app.core.database import get_session_factory
from app.models.analysis import AnalysisRun
from app.services.ai.fake_provider import FakeProvider
from app.services.ai.provider import ProviderConfig
from app.services.ai.resolver import endpoint_fingerprint, matches_consent
from app.services.contract_analysis.engine import PROVIDER_CHANGED_ERROR
from app.worker import process_next
from tests.conftest import csrf_headers
from tests.test_analysis import start, uploaded


class Recording(FakeProvider):
    """The fake provider; `calls` lists every schema it was asked for."""


def settings(**overrides) -> Settings:
    return Settings(**{"ai_system_provider": "fake", **overrides})


def use(app, monkeypatch, queue: Settings, worker: Settings | None = None) -> None:
    """Settings seen by the API when the run is queued, and by the worker when it is processed."""
    app.dependency_overrides[get_settings] = lambda: queue
    monkeypatch.setattr("app.worker.get_settings", lambda: worker or queue)


def put_settings(client, **data):
    response = client.put("/api/ai/settings", json=data, headers=csrf_headers(client))
    assert response.status_code == 200, response.json()


def run_of(client, run_id):
    return client.get(f"/api/analyses/{run_id}").json()


def assert_refused(client, run_id, provider):
    run = run_of(client, run_id)
    assert run["status"] == "failed" and run["error"] == PROVIDER_CHANGED_ERROR
    assert run["results"] == [] and provider.calls == []


def test_account_switching_provider_after_queueing_is_refused(authed_client):
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    put_settings(authed_client, mode="openai", api_key="sk-test-0000000000000000")
    provider = Recording()
    process_next(provider=provider)
    assert_refused(authed_client, run_id, provider)


def test_custom_endpoint_changed_after_queueing_is_refused(app, authed_client, monkeypatch):
    use(app, monkeypatch, settings(ai_allow_private_endpoints=True))
    put_settings(authed_client, mode="custom", base_url="http://localhost:11434/v1", model="llama3.1")
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    put_settings(authed_client, mode="custom", base_url="http://127.0.0.1:8080/v1", model="llama3.1")
    provider = Recording()
    process_next(provider=provider)
    assert_refused(authed_client, run_id, provider)


def test_custom_model_changed_after_queueing_is_refused(app, authed_client, monkeypatch):
    use(app, monkeypatch, settings(ai_allow_private_endpoints=True))
    put_settings(authed_client, mode="custom", base_url="http://localhost:11434/v1", model="llama3.1")
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    put_settings(authed_client, mode="custom", base_url="http://localhost:11434/v1", model="qwen3")
    provider = Recording()
    process_next(provider=provider)
    assert_refused(authed_client, run_id, provider)


def test_operator_changing_the_default_model_is_refused(app, authed_client, monkeypatch):
    queued = settings(ai_system_provider="openai", openai_api_key="sk-test-0000000000000000", ai_model="gpt-a")
    use(app, monkeypatch, queued, queued.model_copy(update={"ai_model": "gpt-b"}))
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    provider = Recording()
    process_next(provider=provider)
    assert_refused(authed_client, run_id, provider)


def test_operator_changing_the_default_destination_is_refused(app, authed_client, monkeypatch):
    queued = settings(ai_system_provider="openai", openai_api_key="sk-test-0000000000000000", openai_base_url="https://a.example.com/v1")
    use(app, monkeypatch, queued, queued.model_copy(update={"openai_base_url": "https://b.example.com/v1"}))
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    provider = Recording()
    process_next(provider=provider)
    assert_refused(authed_client, run_id, provider)


def test_operator_switching_to_the_development_provider_is_refused(app, authed_client, monkeypatch):
    queued = settings(ai_system_provider="openai", openai_api_key="sk-test-0000000000000000")
    use(app, monkeypatch, queued, settings())
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    provider = Recording()
    process_next(provider=provider)
    assert_refused(authed_client, run_id, provider)


def test_rotated_key_for_the_same_destination_still_runs(authed_client):
    put_settings(authed_client, mode="openai", api_key="sk-test-1111111111111111", model="gpt-test")
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    put_settings(authed_client, mode="openai", api_key="sk-test-2222222222222222", model="gpt-test")
    provider = Recording()
    process_next(provider=provider)
    run = run_of(authed_client, run_id)
    assert run["status"] == "completed" and len(provider.calls) == len(run["modules"])


def test_unchanged_default_provider_runs_normally(app, authed_client, monkeypatch):
    queued = settings(ai_system_provider="openai", openai_api_key="sk-test-0000000000000000", ai_model="gpt-a")
    use(app, monkeypatch, queued)
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    provider = Recording()
    process_next(provider=provider)
    run = run_of(authed_client, run_id)
    assert run["status"] == "completed" and run["model"] == "gpt-a" and len(provider.calls) == 7


def test_custom_endpoint_path_change_on_the_same_host_is_refused(app, authed_client, monkeypatch):
    use(app, monkeypatch, settings(ai_allow_private_endpoints=True))
    put_settings(authed_client, mode="custom", base_url="http://localhost:11434/v1", model="llama3.1")
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    put_settings(authed_client, mode="custom", base_url="http://localhost:11434/other-gateway/v1", model="llama3.1")
    provider = Recording()
    process_next(provider=provider)
    assert_refused(authed_client, run_id, provider)


def test_unchanged_custom_endpoint_runs_normally(app, authed_client, monkeypatch):
    use(app, monkeypatch, settings(ai_allow_private_endpoints=True))
    put_settings(authed_client, mode="custom", base_url="http://localhost:11434/v1", model="llama3.1")
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    provider = Recording()
    process_next(provider=provider)
    assert run_of(authed_client, run_id)["status"] == "completed" and len(provider.calls) == 7


def test_run_queued_before_the_fingerprint_existed_is_compared_without_it(app, authed_client, monkeypatch):
    use(app, monkeypatch, settings(ai_allow_private_endpoints=True))
    put_settings(authed_client, mode="custom", base_url="http://localhost:11434/v1", model="llama3.1")
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    with get_session_factory()() as db:
        db.get(AnalysisRun, run_id).provider_endpoint_hash = None  # as for a run queued before migration 0006
        db.commit()
    provider = Recording()
    process_next(provider=provider)
    assert run_of(authed_client, run_id)["status"] == "completed"


def config(base_url: str | None, **overrides) -> ProviderConfig:
    return ProviderConfig(**{"mode": "custom", "label": "x", "model": "m", "api_key": None, "base_url": base_url, **overrides})


def test_endpoint_fingerprint_is_canonical():
    same = endpoint_fingerprint(config("http://LocalHost:11434/v1/"))
    assert same == endpoint_fingerprint(config("http://localhost:11434/v1"))
    assert same == endpoint_fingerprint(config("http://user:secret@localhost:11434/v1?key=abc#frag"))
    assert endpoint_fingerprint(config("https://api.openai.com/v1")) == endpoint_fingerprint(config(None))
    assert endpoint_fingerprint(config("https://api.openai.com:443/v1")) == endpoint_fingerprint(config(None))
    for different in ("https://localhost:11434/v1", "http://localhost:11434/v2", "http://localhost:11435/v1"):
        assert endpoint_fingerprint(config(different)) != same
    assert endpoint_fingerprint(config(None, fake=True)) != endpoint_fingerprint(config(None))
    assert len(same) == 64 and "localhost" not in same


def test_matches_consent_uses_the_fingerprint_when_recorded():
    recorded = config("http://localhost:11434/v1")
    moved = config("http://localhost:11434/gateway/v1")
    record = {"mode": "custom", "label": "x", "model": "m"}
    assert matches_consent(moved, **record)  # legacy record: no fingerprint
    assert not matches_consent(moved, **record, endpoint_hash=endpoint_fingerprint(recorded))
    assert matches_consent(recorded, **record, endpoint_hash=endpoint_fingerprint(recorded))
