"""Rate limits and concurrency caps for re-extraction and page rendering (P5-07)."""

import pytest

from app.dependencies.services import get_document_limits
from app.services import rate_limiter
from app.services.rate_limiter import ConcurrencyLimit, DocumentLimits, RateLimiter
from tests import documents
from tests.conftest import csrf_headers, register, upload

PDF = documents.make_pdf(["1. First page of the agreement.", "2. Second page of the agreement.", "3. Third page."])


@pytest.fixture
def limits(app):
    value = DocumentLimits(
        reextract=RateLimiter(2, 60 * 60),
        page_images=RateLimiter(3, 60),
        reextract_slots=ConcurrencyLimit(1),
        render_slots=ConcurrencyLimit(1),
    )
    app.dependency_overrides[get_document_limits] = lambda: value
    return value


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(rate_limiter.time, "monotonic", lambda: now[0])
    return now


def reextract(client, contract_id):
    return client.post(f"/api/contracts/{contract_id}/extract", headers=csrf_headers(client))


def image(client, contract_id, page=1):
    return client.get(f"/api/contracts/{contract_id}/pages/{page}/image")


def test_reextraction_is_rate_limited_per_user(client, limits, clock):
    register(client, email="a@example.com")
    contract_id = upload(client, "a.pdf", PDF).json()["id"]
    assert [reextract(client, contract_id).status_code for _ in range(2)] == [200, 200]
    refused = reextract(client, contract_id)
    assert refused.status_code == 429
    assert refused.json()["error"]["code"] == "too_many_requests"
    assert refused.json()["error"]["details"]["retry_after_seconds"] > 0

    client.cookies.clear()
    register(client, email="b@example.com")  # another user is unaffected
    other = upload(client, "b.pdf", PDF).json()["id"]
    assert reextract(client, other).status_code == 200


def test_reextraction_recovers_after_the_window(client, limits, clock):
    register(client)
    contract_id = upload(client, "a.pdf", PDF).json()["id"]
    reextract(client, contract_id)
    reextract(client, contract_id)
    assert reextract(client, contract_id).status_code == 429
    clock[0] += 60 * 60 + 1
    assert reextract(client, contract_id).status_code == 200


def test_page_images_are_rate_limited_and_recover(client, limits, clock):
    register(client)
    contract_id = upload(client, "a.pdf", PDF).json()["id"]
    assert [image(client, contract_id, page).status_code for page in (1, 2, 3)] == [200, 200, 200]
    assert image(client, contract_id).status_code == 429
    clock[0] += 61
    response = image(client, contract_id)
    assert response.status_code == 200 and response.headers["content-type"] == "image/png"


def test_busy_server_refuses_instead_of_queueing(client, limits):
    register(client)
    contract_id = upload(client, "a.pdf", PDF).json()["id"]
    with limits.render_slots.slot() as held, limits.reextract_slots.slot():
        assert held
        busy = image(client, contract_id)
        assert busy.status_code == 429 and busy.json()["error"]["code"] == "server_busy"
        assert reextract(client, contract_id).json()["error"]["code"] == "server_busy"
    assert image(client, contract_id).status_code == 200  # the slot is free again
    assert limits.page_images.retry_after(next(iter(limits.page_images._events))) is None  # refusals didn't count


def test_ownership_is_checked_before_limits(client, limits, clock):
    register(client, email="owner@example.com")
    contract_id = upload(client, "a.pdf", PDF).json()["id"]
    client.cookies.clear()
    register(client, email="other@example.com")
    own = upload(client, "b.pdf", PDF).json()["id"]
    reextract(client, own)
    reextract(client, own)
    assert reextract(client, own).status_code == 429
    # Exhausted, yet another user's contract is still "not found", never "too many requests".
    assert reextract(client, contract_id).status_code == 404
    assert image(client, contract_id).status_code == 404


def test_concurrency_limit_releases_its_slot_after_errors():
    limit = ConcurrencyLimit(1)
    with pytest.raises(RuntimeError):
        with limit.slot() as acquired:
            assert acquired
            raise RuntimeError
    with limit.slot() as acquired:
        assert acquired
