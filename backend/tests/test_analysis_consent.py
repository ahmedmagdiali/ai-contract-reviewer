"""An analysis is only ever sent to the destination named in the consent dialog (AR-04).

The run stores the provider mode, label and model when it is queued; the worker resolves the
account's provider again and refuses, before any AI call, if it no longer matches.
"""

import pytest

from app.core.config import Settings, get_settings
from app.services.ai.fake_provider import FakeProvider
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


@pytest.mark.xfail(strict=True, reason="Known limitation: runs store host and port (in the label), not the endpoint path. Needs a provider_endpoint column.")
def test_custom_endpoint_path_change_on_the_same_host_is_refused(app, authed_client, monkeypatch):
    use(app, monkeypatch, settings(ai_allow_private_endpoints=True))
    put_settings(authed_client, mode="custom", base_url="http://localhost:11434/v1", model="llama3.1")
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    put_settings(authed_client, mode="custom", base_url="http://localhost:11434/other-gateway/v1", model="llama3.1")
    provider = Recording()
    process_next(provider=provider)
    assert_refused(authed_client, run_id, provider)
