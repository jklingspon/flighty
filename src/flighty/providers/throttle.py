"""Per-provider pacing that slows within bounds after failures and backs off after a block."""

import random
import threading
import time

JITTER_SHARE = 0.35
FIRST_BACKOFF_S = 60
MAX_BACKOFF_S = 3600
FAILURES_TOLERATED = 1
FAILURES_BEFORE_PAUSE = 20
SLOWER_AFTER_FAILURE = 1.5
FASTER_AFTER_SUCCESS = 0.8
BACKOFF_KEPT_AFTER_SUCCESS = 0.9
MAX_STRETCH = 3.0


class Throttle:
    """Spaces one provider's requests by an interval that repeated failures stretch."""

    def __init__(self, min_interval_s: float, min_rest_s: float = 0.0) -> None:
        self.min_interval_s = min_interval_s
        self.min_rest_s = min_rest_s
        self._lock = threading.Lock()
        self._next_allowed = 0.0
        self._reserved_at = 0.0
        self._backoff_s = 0.0
        self._stretch = 1.0
        self._failures_in_a_row = 0
        self.blocked_until = 0.0

    @property
    def interval_s(self) -> float:
        """The spacing now in force, between the set interval and MAX_STRETCH times it."""
        return self.min_interval_s * self._stretch

    @property
    def is_blocked(self) -> bool:
        return self.blocked_until > time.time()

    def seconds_until_ready(self) -> float:
        with self._lock:
            ready_at = max(self._next_allowed, self.blocked_until)
        return max(0.0, ready_at - time.time())

    def reserve(self) -> None:
        """Called as a request starts, so the next one waits a jittered interval from now."""
        with self._lock:
            self._reserved_at = time.time()
        self._space_from_last_request()

    def record_success(self) -> None:
        with self._lock:
            self._backoff_s = _shortened(self._backoff_s)
            self._failures_in_a_row = 0
            self._stretch = max(1.0, self._stretch * FASTER_AFTER_SUCCESS)
            rested_at = time.time() + self.min_rest_s * self._stretch
            self._next_allowed = max(self._next_allowed, rested_at)

    def record_failure(self) -> float:
        """Stretches the spacing once failures repeat, and pauses a provider that never answers."""
        with self._lock:
            self._failures_in_a_row += 1
            if self._failures_in_a_row > FAILURES_TOLERATED:
                self._stretch = min(MAX_STRETCH, self._stretch * SLOWER_AFTER_FAILURE)
            if self._failures_in_a_row >= FAILURES_BEFORE_PAUSE:
                self.blocked_until = time.time() + MAX_BACKOFF_S
        self._space_from_last_request()
        return self.interval_s

    def record_block(self) -> float:
        """Doubles the pause and returns it. The spacing after it starts out fully stretched."""
        with self._lock:
            self._stretch = MAX_STRETCH
            self._backoff_s = min(MAX_BACKOFF_S, max(FIRST_BACKOFF_S, self._backoff_s * 2))
            self.blocked_until = time.time() + self._backoff_s
            return self._backoff_s

    def _space_from_last_request(self) -> None:
        jitter = random.uniform(0, JITTER_SHARE * self.interval_s)
        with self._lock:
            self._next_allowed = self._reserved_at + self.interval_s + jitter


def _shortened(backoff_s: float) -> float:
    """A single answer between blocks does not end the backoff. A run of answers does."""
    shorter_s = backoff_s * BACKOFF_KEPT_AFTER_SUCCESS
    return shorter_s if shorter_s > FIRST_BACKOFF_S / 2 else 0.0
