import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.core.config import Settings, get_settings
from app.core.database import get_engine
from app.schemas.analysis_outputs import RisksOutput
from app.services.ai.fake_provider import FakeProvider
from app.services.ai.provider import AIProviderError
from app.services.contract_analysis.modules import MODULE_NAMES
from app.worker import process_next
from tests import documents
from tests.conftest import csrf_headers, register, upload

LONG_PDF = documents.make_pdf(
    [
        "1. The Supplier shall deliver the goods within thirty days of each order.",
        "2. The Customer shall pay every invoice within forty five days of receipt.",
        "3. Either party may terminate this agreement with sixty days written notice.",
    ]
)


def start(client, contract_id, consent=True):
    return client.post(f"/api/contracts/{contract_id}/analyses", json={"consent": consent}, headers=csrf_headers(client))


def uploaded(client, content=LONG_PDF, name="supply.pdf"):
    return upload(client, name, content).json()["id"]


def test_provider_info_names_destination(authed_client):
    info = authed_client.get("/api/ai/provider").json()
    assert info["available"] is True and info["mode"] == "system"
    assert "Development provider" in info["label"]


def test_provider_unavailable_without_system_key(app, authed_client):
    app.dependency_overrides[get_settings] = lambda: Settings(ai_system_provider="openai", openai_api_key="")
    info = authed_client.get("/api/ai/provider").json()
    assert info["available"] is False and "Settings" in info["reason"]
    contract_id = uploaded(authed_client)
    assert start(authed_client, contract_id).json()["error"]["code"] == "ai_not_configured"


def test_full_analysis_run_with_grounded_results(authed_client, caplog):
    # INFO level so every log call actually builds its record (catches reserved `extra` keys).
    caplog.set_level(logging.INFO)
    contract_id = uploaded(authed_client)
    queued = start(authed_client, contract_id)
    assert queued.status_code == 202
    run = queued.json()
    assert run["status"] == "queued" and run["modules"] == MODULE_NAMES

    assert process_next() is True
    assert process_next() is False

    result = authed_client.get(f"/api/analyses/{run['id']}").json()
    assert result["status"] == "completed"
    outputs = {r["module"]: r["output"] for r in result["results"]}
    assert set(outputs) == set(MODULE_NAMES)

    findings = outputs["risks"]["findings"]
    verified = [f for f in findings if f["source_verified"]]
    invented = [f for f in findings if not f["source_verified"]]
    assert len(verified) == 3 and all(f["page_number"] in (1, 2, 3) for f in verified)
    assert len(invented) == 1 and invented[0]["page_number"] is None

    listing = authed_client.get(f"/api/contracts/{contract_id}/analyses").json()
    assert [r["id"] for r in listing] == [run["id"]]


def test_consent_is_required(authed_client):
    contract_id = uploaded(authed_client)
    response = start(authed_client, contract_id, consent=False)
    assert response.status_code == 400 and response.json()["error"]["code"] == "consent_required"


def test_contract_without_text_cannot_be_analysed(authed_client):
    contract_id = uploaded(authed_client, documents.make_image_only_pdf(), "scan.pdf")
    assert start(authed_client, contract_id).json()["error"]["code"] == "no_text_to_analyze"


def test_only_one_active_run_per_contract(authed_client):
    contract_id = uploaded(authed_client)
    assert start(authed_client, contract_id).status_code == 202
    second = start(authed_client, contract_id)
    assert second.status_code == 409 and second.json()["error"]["code"] == "analysis_in_progress"


def test_daily_limit(app, authed_client):
    app.dependency_overrides[get_settings] = lambda: Settings(ai_system_provider="fake", ai_max_runs_per_user_per_day=1)
    first, second = uploaded(authed_client), uploaded(authed_client, name="b.pdf")
    assert start(authed_client, first).status_code == 202
    assert start(authed_client, second).status_code == 429


def test_contract_too_long(app, authed_client):
    app.dependency_overrides[get_settings] = lambda: Settings(ai_system_provider="fake", ai_max_input_chars=10)
    assert start(authed_client, uploaded(authed_client)).json()["error"]["code"] == "contract_too_long"


def test_other_users_cannot_see_or_start_analyses(client):
    register(client, email="owner@example.com")
    contract_id = uploaded(client)
    run_id = start(client, contract_id).json()["id"]
    client.cookies.clear()
    register(client, email="other@example.com")
    assert client.get(f"/api/analyses/{run_id}").status_code == 404
    assert client.get(f"/api/contracts/{contract_id}/analyses").status_code == 404
    assert start(client, contract_id).status_code == 404


def test_provider_failure_marks_run_failed_with_safe_message(authed_client):
    class Broken:
        def generate(self, **_):
            raise AIProviderError("The AI provider rejected the API key.")

    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    process_next(provider=Broken())
    run = authed_client.get(f"/api/analyses/{run_id}").json()
    assert run["status"] == "failed" and run["error"] == "The AI provider rejected the API key."
    assert all(r["status"] == "failed" for r in run["results"])


def test_partial_failure(authed_client):
    class FailsRisks(FakeProvider):
        def generate(self, *, system, user, schema):
            if schema is RisksOutput:
                raise AIProviderError("The AI provider did not respond in time.")
            return super().generate(system=system, user=user, schema=schema)

    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    process_next(provider=FailsRisks())
    run = authed_client.get(f"/api/analyses/{run_id}").json()
    assert run["status"] == "partial"
    statuses = {r["module"]: r["status"] for r in run["results"]}
    assert statuses["risks"] == "failed" and statuses["summary"] == "completed"


def test_stale_running_job_is_marked_interrupted(authed_client):
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    with get_engine().begin() as connection:
        connection.execute(
            text("UPDATE analysis_runs SET status = 'running', started_at = :t"),
            {"t": datetime.now(UTC) - timedelta(hours=2)},
        )
    process_next()
    assert authed_client.get(f"/api/analyses/{run_id}").json()["status"] == "failed"


def test_deleting_contract_deletes_its_analyses(authed_client):
    contract_id = uploaded(authed_client)
    run_id = start(authed_client, contract_id).json()["id"]
    process_next()
    authed_client.delete(f"/api/contracts/{contract_id}", headers=csrf_headers(authed_client))
    assert authed_client.get(f"/api/analyses/{run_id}").status_code == 404


# Per-account AI settings ------------------------------------------------------------------------


def put_settings(client, **body):
    return client.put("/api/ai/settings", json=body, headers=csrf_headers(client))


def test_default_settings_use_system_provider(authed_client):
    settings = authed_client.get("/api/ai/settings").json()
    assert settings["mode"] == "system" and settings["system_available"] is True
    assert settings["has_api_key"] is False


def test_own_openai_key_is_encrypted_and_never_returned(authed_client):
    response = put_settings(authed_client, mode="openai", api_key="sk-proj-abcdef123456", model="gpt-test")
    assert response.status_code == 200
    body = response.json()
    assert body["has_api_key"] is True and body["api_key_hint"] == "3456"
    assert "sk-proj" not in response.text and "sk-proj" not in authed_client.get("/api/ai/settings").text
    with get_engine().connect() as connection:
        stored = connection.execute(text("SELECT api_key_encrypted FROM user_ai_settings")).scalar_one()
    assert "sk-proj" not in stored

    info = authed_client.get("/api/ai/provider").json()
    assert info == {"available": True, "mode": "openai", "label": "OpenAI (your API key)", "model": "gpt-test", "chat_model": "gpt-test", "reason": None}

    # Saving again without a key keeps the stored one.
    assert put_settings(authed_client, mode="openai", model="gpt-other").json()["has_api_key"] is True


def test_openai_mode_requires_key(authed_client):
    response = put_settings(authed_client, mode="openai")
    assert response.status_code == 400 and response.json()["error"]["code"] == "invalid_ai_settings"


def test_custom_endpoint_private_address_blocked_on_this_server(authed_client):
    response = put_settings(authed_client, mode="custom", base_url="http://localhost:11434/v1", model="llama3.1")
    assert response.status_code == 400 and response.json()["error"]["code"] == "unsafe_endpoint"


def test_custom_local_endpoint_allowed_when_enabled(app, authed_client):
    app.dependency_overrides[get_settings] = lambda: Settings(ai_system_provider="fake", ai_allow_private_endpoints=True)
    response = put_settings(authed_client, mode="custom", base_url="http://localhost:11434/v1/", model="llama3.1")
    assert response.status_code == 200 and response.json()["base_url"] == "http://localhost:11434/v1"
    info = authed_client.get("/api/ai/provider").json()
    assert info["label"] == "Custom endpoint (localhost:11434)" and info["model"] == "llama3.1"


def test_run_records_provider_snapshot(app, authed_client):
    app.dependency_overrides[get_settings] = lambda: Settings(ai_system_provider="fake", ai_allow_private_endpoints=True)
    put_settings(authed_client, mode="custom", base_url="http://localhost:11434/v1", model="llama3.1", api_key="local-key-1234")
    run = start(authed_client, uploaded(authed_client)).json()
    assert run["provider_label"] == "Custom endpoint (localhost:11434)" and run["model"] == "llama3.1"
    assert "local-key" not in str(run)


def test_connection_test_with_system_fake_provider(authed_client):
    result = authed_client.post("/api/ai/settings/test", headers=csrf_headers(authed_client)).json()
    assert result["ok"] is True


def test_switching_back_to_system(authed_client):
    put_settings(authed_client, mode="openai", api_key="sk-proj-abcdef123456")
    assert put_settings(authed_client, mode="system").json()["mode"] == "system"
    assert authed_client.get("/api/ai/provider").json()["mode"] == "system"


def test_unexpected_engine_crash_marks_run_failed(authed_client, monkeypatch):
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]

    def explode(self, run):
        raise RuntimeError("boom")

    monkeypatch.setattr("app.worker.AnalysisEngine.process", explode)
    process_next()
    run = authed_client.get(f"/api/analyses/{run_id}").json()
    assert run["status"] == "failed" and "unexpectedly" in run["error"]


def test_nul_characters_in_model_output_are_stored_safely(authed_client):
    """Regression: a real model returned "\\u0000" in a party name and the whole run failed to save."""
    from app.schemas.analysis_outputs import SummaryOutput

    class NulProvider(FakeProvider):
        def generate(self, *, system, user, schema):
            generation = super().generate(system=system, user=user, schema=schema)
            if schema is SummaryOutput:
                generation.output.parties[0].name = "\x00Acme\x07 LLC"
            return generation

    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    process_next(provider=NulProvider())
    run = authed_client.get(f"/api/analyses/{run_id}").json()
    assert run["status"] == "completed"
    summary = next(r for r in run["results"] if r["module"] == "summary")
    assert summary["output"]["parties"][0]["name"] == "Acme LLC"


def test_database_failure_while_saving_marks_run_failed(authed_client, monkeypatch):
    """Regression: a failed database write left the session unusable, the crash handler itself
    raised PendingRollbackError, and the run stayed 'running' until the stale-job timeout."""
    from app.schemas.analysis_outputs import SummaryOutput

    class NulProvider(FakeProvider):
        def generate(self, *, system, user, schema):
            generation = super().generate(system=system, user=user, schema=schema)
            if schema is SummaryOutput:
                generation.output.parties[0].name = "\x00"
            return generation

    # Disable sanitising so the write really fails inside PostgreSQL, as it did in production.
    monkeypatch.setattr("app.services.contract_analysis.engine.sanitize_output", lambda node: node)
    run_id = start(authed_client, uploaded(authed_client)).json()["id"]
    process_next(provider=NulProvider())
    run = authed_client.get(f"/api/analyses/{run_id}").json()
    assert run["status"] == "failed" and "unexpectedly" in run["error"]
