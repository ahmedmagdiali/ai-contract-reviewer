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
