import random
import time

import pytest

from flighty.providers.throttle import (
    FAILURES_BEFORE_PAUSE,
    FIRST_BACKOFF_S,
    JITTER_SHARE,
    MAX_BACKOFF_S,
    MAX_STRETCH,
    Throttle,
)

T_START = 1_000_000.0
ANSWERS_THAT_END_A_BACKOFF = 15


class SteppedClock:
    def __init__(self, monkeypatch):
        self.t_now = T_START
        monkeypatch.setattr(time, "time", self.read)

    def read(self) -> float:
        return self.t_now

    def advance(self, seconds: float) -> None:
        self.t_now += seconds


@pytest.fixture
def clock(monkeypatch):
    return SteppedClock(monkeypatch)


@pytest.fixture
def no_jitter(monkeypatch):
    def lowest(low: float, high: float) -> float:
        return low

    monkeypatch.setattr(random, "uniform", lowest)


def test_reserve_spaces_requests_by_the_interval_and_some_jitter(clock):
    throttle = Throttle(5.0)
    throttle.reserve()
    assert 5.0 <= throttle.seconds_until_ready() <= 5.0 * (1 + JITTER_SHARE)
    clock.advance(7.0)
    assert throttle.seconds_until_ready() == 0


def test_each_failure_stretches_the_interval_up_to_a_bound(clock, no_jitter):
    throttle = Throttle(10.0)
    throttle.reserve()
    intervals = [throttle.record_failure() for _ in range(6)]
    assert intervals == [10.0, 15.0, 22.5, 30.0, 30.0, 30.0]
    assert throttle.seconds_until_ready() == 10.0 * MAX_STRETCH
    assert throttle.blocked_until == 0


def test_the_stretched_interval_counts_from_the_start_of_the_failed_request(clock, no_jitter):
    throttle = Throttle(10.0)
    throttle.reserve()
    clock.advance(12.0)
    throttle.record_failure()
    assert throttle.seconds_until_ready() == 0
    throttle.record_failure()
    assert throttle.seconds_until_ready() == 3.0
    clock.advance(5.0)
    assert throttle.seconds_until_ready() == 0


def test_successes_shrink_the_interval_back_to_the_set_one(clock, no_jitter):
    throttle = Throttle(10.0)
    for _ in range(4):
        throttle.record_failure()
    throttle.record_success()
    assert throttle.interval_s == pytest.approx(24.0)
    throttle.record_failure()
    assert throttle.interval_s == pytest.approx(24.0)
    for _ in range(4):
        throttle.record_success()
    assert throttle.interval_s == 10.0


def test_a_success_leaves_the_wait_of_the_interval_as_it_was(clock, no_jitter):
    throttle = Throttle(10.0)
    throttle.reserve()
    clock.advance(4.0)
    throttle.record_success()
    assert throttle.seconds_until_ready() == 6.0


def test_a_rest_is_kept_after_an_answer_that_took_longer_than_the_interval(clock, no_jitter):
    throttle = Throttle(10.0, min_rest_s=5.0)
    throttle.reserve()
    clock.advance(12.0)
    throttle.record_success()
    assert throttle.seconds_until_ready() == 5.0


def test_a_changed_interval_keeps_the_stretch(clock, no_jitter):
    throttle = Throttle(10.0)
    throttle.record_failure()
    throttle.record_failure()
    throttle.min_interval_s = 4.0
    assert throttle.interval_s == 6.0


def test_a_block_backs_off_for_a_minute_and_doubles_until_a_run_of_answers(clock):
    throttle = Throttle(0.0)
    assert throttle.record_block() == FIRST_BACKOFF_S
    assert throttle.seconds_until_ready() == FIRST_BACKOFF_S
    assert throttle.record_block() == 2 * FIRST_BACKOFF_S
    for _ in range(ANSWERS_THAT_END_A_BACKOFF):
        throttle.record_success()
    assert throttle.record_block() == FIRST_BACKOFF_S


def test_the_backoff_grows_while_every_other_request_is_blocked(clock):
    throttle = Throttle(0.0)
    waits = []
    for _ in range(5):
        waits.append(throttle.record_block())
        throttle.record_success()
    assert waits == sorted(waits)
    assert waits[-1] > 5 * FIRST_BACKOFF_S


def test_the_backoff_after_blocks_stops_growing_at_an_hour(clock):
    throttle = Throttle(0.0)
    waits = [throttle.record_block() for _ in range(10)]
    assert waits[-1] == MAX_BACKOFF_S


def test_the_first_requests_after_a_block_are_spaced_the_furthest(clock, no_jitter):
    throttle = Throttle(10.0)
    throttle.record_block()
    clock.advance(FIRST_BACKOFF_S)
    throttle.reserve()
    assert throttle.seconds_until_ready() == 10.0 * MAX_STRETCH


def test_a_provider_that_never_answers_is_tried_once_an_hour(clock):
    throttle = Throttle(0.0)
    for _ in range(FAILURES_BEFORE_PAUSE - 1):
        throttle.record_failure()
    assert throttle.seconds_until_ready() == 0
    throttle.record_failure()
    assert throttle.seconds_until_ready() == MAX_BACKOFF_S
    clock.advance(MAX_BACKOFF_S)
    throttle.record_failure()
    assert throttle.seconds_until_ready() == MAX_BACKOFF_S
    throttle.record_success()
    clock.advance(MAX_BACKOFF_S)
    throttle.record_failure()
    assert throttle.seconds_until_ready() == 0
