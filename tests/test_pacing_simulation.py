import random

import pytest

from pacing_simulation import (
    CALM_HOURS,
    WHOLE_DAY,
    SimulatedClock,
    new_policy,
    old_policy,
    replay,
)

SEEDS = (1, 2, 3, 4)


@pytest.fixture
def clock(monkeypatch):
    random.seed(1)
    return SimulatedClock(monkeypatch)


@pytest.mark.parametrize("seed", SEEDS)
def test_adaptive_pacing_keeps_the_most_wanted_slots_fresher_than_the_backoff_did(app, clock, seed):
    before = replay(app, clock, old_policy(), WHOLE_DAY, seed)
    after = replay(app, clock, new_policy(app), WHOLE_DAY, seed)
    assert after.mean_age_s < before.mean_age_s / 2
    assert after.worst_age_s < before.worst_age_s / 2
    assert after.sweeps > before.sweeps


@pytest.mark.parametrize("seed", SEEDS)
def test_adaptive_pacing_also_helps_while_refusals_are_rare(app, clock, seed):
    before = replay(app, clock, old_policy(), CALM_HOURS, seed)
    after = replay(app, clock, new_policy(app), CALM_HOURS, seed)
    assert after.mean_age_s < before.mean_age_s
    assert after.worst_age_s < before.worst_age_s


def test_the_same_probes_are_refused_under_either_pacing(app, clock):
    before = replay(app, clock, old_policy(), WHOLE_DAY, seed=1)
    after = replay(app, clock, new_policy(app), WHOLE_DAY, seed=1)
    assert 0.35 < before.refused_share < 0.45
    assert 0.35 < after.refused_share < 0.45
