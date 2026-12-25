"""Per-provider pacing with exponential backoff after refusals."""

import random
import threading
import time

JITTER_SHARE = 0.35
FIRST_BACKOFF_S = 60
MAX_BACKOFF_S = 3600
FAILURES_BEFORE_BACKOFF = 3


class Throttle:
    def __init__(self, min_interval_s: float) -> None:
        self.min_interval_s = min_interval_s
        self._lock = threading.Lock()
        self._next_allowed = 0.0
        self._backoff_s = 0.0
        self._consecutive_failures = 0
        self.blocked_until = 0.0

    def seconds_until_ready(self) -> float:
        with self._lock:
            ready_at = max(self._next_allowed, self.blocked_until)
        return max(0.0, ready_at - time.time())

    def reserve(self) -> None:
        jitter = random.uniform(0, JITTER_SHARE * self.min_interval_s)
        with self._lock:
            self._next_allowed = time.time() + self.min_interval_s + jitter

    def record_success(self) -> None:
        with self._lock:
            self._backoff_s = 0.0
            self._consecutive_failures = 0

    def record_failure(self) -> float:
        """Back off once several requests in a row have failed."""
        with self._lock:
            self._consecutive_failures += 1
            persistent = self._consecutive_failures >= FAILURES_BEFORE_BACKOFF
        return self.record_block() if persistent else 0.0

    def record_block(self) -> float:
        with self._lock:
            self._backoff_s = min(MAX_BACKOFF_S, max(FIRST_BACKOFF_S, self._backoff_s * 2))
            self.blocked_until = time.time() + self._backoff_s
            return self._backoff_s
