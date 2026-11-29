from app.services.rate_limiter import RateLimiter


def test_limiter_blocks_after_max_events_and_resets():
    limiter = RateLimiter(max_events=2, window_seconds=60)
    assert limiter.retry_after("k") is None
    limiter.record("k")
    assert limiter.retry_after("k") is None
    limiter.record("k")
    assert 0 < limiter.retry_after("k") <= 60
    assert limiter.retry_after("other") is None
    limiter.reset("k")
    assert limiter.retry_after("k") is None


def test_limiter_forgets_events_outside_window(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr("app.services.rate_limiter.time.monotonic", lambda: clock[0])
    limiter = RateLimiter(max_events=1, window_seconds=10)
    limiter.record("k")
    assert limiter.retry_after("k") is not None
    clock[0] += 11
    assert limiter.retry_after("k") is None
