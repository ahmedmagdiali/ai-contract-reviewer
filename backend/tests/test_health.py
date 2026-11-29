def test_health_reports_database_ok(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_responses_carry_request_id_and_security_headers(client):
    response = client.get("/api/health", headers={"X-Request-ID": "abc123"})
    assert response.headers["X-Request-ID"] == "abc123"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"


def test_public_config_exposes_upload_limit(client):
    response = client.get("/api/config")
    assert response.status_code == 200
    assert response.json() == {"max_upload_size_mb": 20, "supported_formats": ["pdf", "docx"]}


def test_queue_health_reports_stalled_jobs(authed_client, sample_pdf):
    from sqlalchemy import text

    from app.core.database import get_engine
    from tests.conftest import csrf_headers, upload

    assert authed_client.get("/api/health/queue").json() == {"status": "ok", "queued": 0}
    contract_id = upload(authed_client, "a.pdf", sample_pdf).json()["id"]
    authed_client.post(f"/api/contracts/{contract_id}/analyses", json={"consent": True}, headers=csrf_headers(authed_client))
    assert authed_client.get("/api/health/queue").json() == {"status": "ok", "queued": 1}
    with get_engine().begin() as connection:
        connection.execute(text("UPDATE analysis_runs SET created_at = now() - interval '1 hour'"))
    stalled = authed_client.get("/api/health/queue")
    assert stalled.status_code == 503 and stalled.json()["status"] == "stalled"
