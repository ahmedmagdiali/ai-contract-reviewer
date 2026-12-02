"""Stale analyses (AR-10) and pages without readable text (AR-09)."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.core.database import get_engine
from app.services.ai.fake_provider import FakeProvider
from app.services.contract_chat.analysis_map import analysis_pages
from app.worker import process_next
from tests import documents
from tests.conftest import csrf_headers, register, upload
from tests.test_analysis import LONG_PDF, start, uploaded

# Page 2 is an image only (a scanned page inside a text PDF).
MIXED_PDF = documents.make_pdf(["1. The Supplier shall deliver the goods within thirty days of each order.", "",
                                "3. The Customer shall pay every invoice within forty five days of receipt."])


def reextract(client, contract_id):
    return client.post(f"/api/contracts/{contract_id}/extract", headers=csrf_headers(client))


def run_of(client, run_id):
    return client.get(f"/api/analyses/{run_id}").json()


def test_analysis_is_stale_after_the_contract_is_extracted_again(authed_client):
    contract_id = uploaded(authed_client)
    run_id = start(authed_client, contract_id).json()["id"]
    process_next()
    assert run_of(authed_client, run_id)["stale"] is False

    assert reextract(authed_client, contract_id).status_code == 200
    stale = run_of(authed_client, run_id)
    assert stale["stale"] is True and stale["status"] == "completed" and stale["results"]  # history kept
    assert stale["pages_without_text"] is None  # unknown for an earlier text
    assert authed_client.get(f"/api/contracts/{contract_id}/analyses").json()[0]["stale"] is True

    new_id = start(authed_client, contract_id).json()["id"]  # nothing is re-run automatically
    process_next()
    assert run_of(authed_client, new_id)["stale"] is False


def test_run_queued_before_reextraction_but_processed_after_is_current(authed_client):
    contract_id = uploaded(authed_client)
    run_id = start(authed_client, contract_id).json()["id"]
    reextract(authed_client, contract_id)
    process_next()  # reads the new text
    assert run_of(authed_client, run_id)["stale"] is False


def test_reextraction_during_generation_makes_the_results_stale(authed_client):
    contract_id = uploaded(authed_client)
    run_id = start(authed_client, contract_id).json()["id"]

    class ReextractedMidway(FakeProvider):
        def generate(self, **kwargs):
            with get_engine().begin() as connection:
                connection.execute(text("UPDATE contracts SET extracted_at = :t"), {"t": datetime.now(UTC) + timedelta(seconds=1)})
            return super().generate(**kwargs)

    process_next(provider=ReextractedMidway())
    run = run_of(authed_client, run_id)
    assert run["status"] == "completed" and run["stale"] is True


def test_chat_ignores_a_stale_analysis_map(authed_client):
    from app.core.database import get_session_factory
    from app.models.analysis import AnalysisRun
    from app.models.contract import Contract

    contract_id = uploaded(authed_client)
    run_id = start(authed_client, contract_id).json()["id"]
    process_next()
    with get_session_factory()() as db:
        run, contract = db.get(AnalysisRun, run_id), db.get(Contract, contract_id)
        assert analysis_pages(contract, run)
    reextract(authed_client, contract_id)
    with get_session_factory()() as db:
        assert analysis_pages(db.get(Contract, contract_id), db.get(AnalysisRun, run_id)) == []


def test_pages_without_text_are_disclosed_on_the_contract_and_the_analysis(authed_client):
    contract_id = upload(authed_client, "mixed.pdf", MIXED_PDF).json()["id"]
    contract = authed_client.get(f"/api/contracts/{contract_id}").json()
    assert contract["extraction_status"] == "completed" and contract["pages_without_text"] == [2]
    assert authed_client.get("/api/contracts").json()["items"][0]["pages_without_text"] is None  # lists skip it

    run_id = start(authed_client, contract_id).json()["id"]
    assert run_of(authed_client, run_id)["pages_without_text"] is None  # not read yet
    process_next()
    assert run_of(authed_client, run_id)["pages_without_text"] == [2]


def test_fully_readable_contract_reports_no_missing_pages(authed_client):
    contract_id = uploaded(authed_client, LONG_PDF)
    assert authed_client.get(f"/api/contracts/{contract_id}").json()["pages_without_text"] == []
    assert reextract(authed_client, contract_id).json()["pages_without_text"] == []


def test_other_users_cannot_read_staleness_or_coverage(client):
    register(client, email="owner@example.com")
    contract_id = upload(client, "mixed.pdf", MIXED_PDF).json()["id"]
    run_id = start(client, contract_id).json()["id"]
    client.cookies.clear()
    register(client, email="other@example.com")
    assert client.get(f"/api/contracts/{contract_id}").status_code == 404
    assert client.get(f"/api/analyses/{run_id}").status_code == 404
