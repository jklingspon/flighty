"""The Explore lane replayed against a refusal process, under the old and the new pacing.

The rates come from the live probe log of 2026-12-24. Over the whole day 28 percent of the probes
after an answer were refused and 59 percent of those after a refusal. In its calmest three hours
the shares were 20 and 33 percent. An answer took 17 s and a refusal 22 s.
"""

import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from flighty.app import App
from flighty.clock import SECONDS_PER_HOUR
from flighty.providers.throttle import Throttle
from flighty.scan import sentinel
from flighty.scan.sentinel import Slot

ANSWER_TAKES_S = 17.0
REFUSAL_TAKES_S = 22.0
EXPLORE_INTERVAL_S = 20.0
EXPLORE_REST_S = 5.0
TURNS_PER_ARM = 3
REPLAYED_HOURS = 24
T_START = 2_000_000_000.0
INTEREST = {"AS": 3.0, "NA": 3.0, "EU": 2.0, "SA": 2.0, "AF": 2.0, "OC": 2.0}
MOST_WANTED = 3.0
OLD_JITTER_SHARE = 0.35
OLD_FIRST_BACKOFF_S = 60
OLD_MAX_BACKOFF_S = 3600
OLD_FAILURES_BEFORE_BACKOFF = 3


@dataclass(frozen=True)
class RefusalRates:
    """The chance that a probe is refused, given what came of the probe before it."""

    after_an_answer: float
    after_a_refusal: float


WHOLE_DAY = RefusalRates(after_an_answer=0.28, after_a_refusal=0.59)
CALM_HOURS = RefusalRates(after_an_answer=0.20, after_a_refusal=0.33)


class Pacing(Protocol):
    def seconds_until_ready(self) -> float: ...
    def reserve(self) -> None: ...
    def record_success(self) -> None: ...
    def record_failure(self) -> float: ...


class SimulatedClock:
    def __init__(self, monkeypatch) -> None:
        self.t_now = T_START
        monkeypatch.setattr(time, "time", self.read)

    def read(self) -> float:
        return self.t_now

    def advance(self, seconds: float) -> None:
        self.t_now += seconds


class BackoffThrottle:
    """The pacing before it adapted: a fixed interval, and a doubling block after three failures."""

    def __init__(self, interval_s: float) -> None:
        self._interval_s = interval_s
        self._t_next = 0.0
        self._t_unblocked = 0.0
        self._backoff_s = 0.0
        self._failures_in_a_row = 0

    def seconds_until_ready(self) -> float:
        return max(0.0, max(self._t_next, self._t_unblocked) - time.time())

    def reserve(self) -> None:
        jitter = random.uniform(0, OLD_JITTER_SHARE * self._interval_s)
        self._t_next = time.time() + self._interval_s + jitter

    def record_success(self) -> None:
        self._backoff_s = 0.0
        self._failures_in_a_row = 0

    def record_failure(self) -> float:
        self._failures_in_a_row += 1
        if self._failures_in_a_row < OLD_FAILURES_BEFORE_BACKOFF:
            return 0.0
        doubled = max(OLD_FIRST_BACKOFF_S, self._backoff_s * 2)
        self._backoff_s = min(OLD_MAX_BACKOFF_S, doubled)
        self._t_unblocked = time.time() + self._backoff_s
        return self._backoff_s


class RotatingSlots:
    """The slot order before it adapted: the slot tried longest ago, whatever came of it."""

    def __init__(self) -> None:
        self._t_tried: dict[str, float] = {}

    def next_slot(self, candidates: list[Slot]) -> Slot:
        return min(candidates, key=self._t_last_tried)

    def mark_run(self, slot: Slot, swept: bool) -> None:
        self._t_tried[slot.key] = time.time()

    def _t_last_tried(self, slot: Slot) -> float:
        return self._t_tried.get(slot.key, 0.0)


class UrgentSlots:
    """The slot order of flighty.scan.sentinel, kept in the test database."""

    def __init__(self, app: App) -> None:
        self._db = app.db

    def next_slot(self, candidates: list[Slot]) -> Slot:
        return sentinel.next_slot(self._db, candidates)

    def mark_run(self, slot: Slot, swept: bool) -> None:
        sentinel.mark_run(self._db, slot, swept)


@dataclass(frozen=True)
class Policy:
    pacing: Pacing
    order: RotatingSlots | UrgentSlots


@dataclass
class Outcome:
    """What a replay measured. Ages are those of the slots of the most wanted regions."""

    probes: int = 0
    refused: int = 0
    sweeps: int = 0
    summed_age_s: float = 0.0
    measured_s: float = 0.0
    worst_age_s: float = 0.0

    @property
    def mean_age_s(self) -> float:
        return self.summed_age_s / self.measured_s

    @property
    def refused_share(self) -> float:
        return self.refused / self.probes


def old_policy() -> Policy:
    return Policy(BackoffThrottle(EXPLORE_INTERVAL_S), RotatingSlots())


def new_policy(app: App) -> Policy:
    return Policy(Throttle(EXPLORE_INTERVAL_S, EXPLORE_REST_S), UrgentSlots(app))


def replay(
    app: App, clock: SimulatedClock, policy: Policy, rates: RefusalRates, seed: int
) -> Outcome:
    """Runs the Explore lane for a day: two sentinel turns, then one turn of a scan arm."""
    draws = random.Random(seed)
    slots = sentinel.slots(app.settings, INTEREST)
    t_swept = dict.fromkeys((slot.key for slot in slots if slot.weight == MOST_WANTED), clock.t_now)
    outcome = Outcome()
    t_end = clock.t_now + REPLAYED_HOURS * SECONDS_PER_HOUR
    was_refused = False
    while clock.t_now < t_end:
        t_turn_started = clock.t_now
        refusal_chance = rates.after_a_refusal if was_refused else rates.after_an_answer
        was_refused = draws.random() < refusal_chance
        _probe(clock, policy.pacing, was_refused)
        outcome.probes += 1
        outcome.refused += was_refused
        if outcome.probes % TURNS_PER_ARM:
            slot = policy.order.next_slot(slots)
            policy.order.mark_run(slot, swept=not was_refused)
            _note_sweep(outcome, t_swept, slot, was_refused, clock.t_now)
        _measure_ages(outcome, t_swept, clock.t_now, clock.t_now - t_turn_started)
    return outcome


def _probe(clock: SimulatedClock, pacing: Pacing, is_refused: bool) -> None:
    """Waits for the pacing, then spends the time of one request and tells the pacing its end."""
    clock.advance(pacing.seconds_until_ready())
    pacing.reserve()
    clock.advance(REFUSAL_TAKES_S if is_refused else ANSWER_TAKES_S)
    record: Callable[[], object] = pacing.record_failure if is_refused else pacing.record_success
    record()


def _note_sweep(
    outcome: Outcome, t_swept: dict[str, float], slot: Slot, was_refused: bool, t_now: float
) -> None:
    if was_refused:
        return
    outcome.sweeps += 1
    if slot.key in t_swept:
        t_swept[slot.key] = t_now


def _measure_ages(
    outcome: Outcome, t_swept: dict[str, float], t_now: float, turn_took_s: float
) -> None:
    ages_s = [t_now - t_last for t_last in t_swept.values()]
    outcome.summed_age_s += turn_took_s * sum(ages_s) / len(ages_s)
    outcome.measured_s += turn_took_s
    outcome.worst_age_s = max(outcome.worst_age_s, *ages_s)
