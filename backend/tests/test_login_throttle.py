from app.services.login_throttle import LoginThrottle


def test_throttle_blocks_after_max_failures_and_resets():
    throttle = LoginThrottle(max_failures=2, window_seconds=60)
    assert throttle.retry_after("k") is None
    throttle.record_failure("k")
    assert throttle.retry_after("k") is None
    throttle.record_failure("k")
    assert 0 < throttle.retry_after("k") <= 60
    assert throttle.retry_after("other") is None
    throttle.reset("k")
    assert throttle.retry_after("k") is None


def test_throttle_forgets_failures_outside_window(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr("app.services.login_throttle.time.monotonic", lambda: clock[0])
    throttle = LoginThrottle(max_failures=1, window_seconds=10)
    throttle.record_failure("k")
    assert throttle.retry_after("k") is not None
    clock[0] += 11
    assert throttle.retry_after("k") is None
