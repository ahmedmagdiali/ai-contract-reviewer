"""In-process sliding-window rate limiting (per client IP for the auth endpoints).

Kept in memory deliberately (no Redis): it protects a single-process deployment, which is the
default. With several API processes each keeps its own counters, so the effective limit is
multiplied by the process count. Per-email limits on login codes are enforced in the database
and are not affected.
"""

import threading
import time
from collections import defaultdict, deque
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass


class RateLimiter:
    def __init__(self, max_events: int, window_seconds: int) -> None:
        self.max_events = max_events
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        events = self._events[key]
        while events and now - events[0] > self.window_seconds:
            events.popleft()
        if not events:
            del self._events[key]
        return events

    def retry_after(self, key: str) -> int | None:
        """Seconds until another event is allowed, or None if under the limit."""
        now = time.monotonic()
        with self._lock:
            events = self._prune(key, now)
            if len(events) < self.max_events:
                return None
            return max(1, int(self.window_seconds - (now - events[0])))

    def record(self, key: str) -> None:
        with self._lock:
            self._events[key].append(time.monotonic())

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)


class ConcurrencyLimit:
    """At most `slots` operations at once in this process; extra callers are refused, not queued
    (a waiting request would hold a worker thread, which is what the limit protects)."""

    def __init__(self, slots: int) -> None:
        self._slots = threading.BoundedSemaphore(max(1, slots))

    @contextmanager
    def slot(self) -> Iterator[bool]:
        acquired = self._slots.acquire(blocking=False)
        try:
            yield acquired
        finally:
            if acquired:
                self._slots.release()


@dataclass(frozen=True)
class DocumentLimits:
    """Per-user rate limits and process-wide concurrency caps for expensive document operations."""

    reextract: RateLimiter
    page_images: RateLimiter
    reextract_slots: ConcurrencyLimit
    render_slots: ConcurrencyLimit
