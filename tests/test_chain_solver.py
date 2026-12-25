import itertools
import random
from dataclasses import dataclass

import pytest

from flighty.chain.solver import HOME, MAX_STOPS, Leg, LegLookup, Stay, solve_chain


def random_lookup(rng: random.Random, stop_count: int, days: int, density: float):
    table = {}
    for source in range(stop_count + 1):
        for target in range(stop_count + 1):
            for day in range(days):
                if source != target and rng.random() < density:
                    price = float(rng.randint(40, 900))
                    table[(source, target, day)] = Leg(price, str(source), str(target), day)
    return lambda source, target, day: table.get((source, target, day))


@dataclass(frozen=True)
class Puzzle:
    stays: list[Stay]
    days: int
    leg: LegLookup


def brute_force(puzzle: Puzzle) -> float | None:
    orders = itertools.permutations(range(1, len(puzzle.stays) + 1))
    starts = itertools.product(orders, range(puzzle.days))
    costs = [_cheapest_from(puzzle, order, HOME, first_day) for order, first_day in starts]
    return min((cost for cost in costs if cost is not None), default=None)


def _cheapest_from(puzzle: Puzzle, remaining: tuple, city: int, day: int) -> float | None:
    target = remaining[0] if remaining else HOME
    hop = puzzle.leg(city, target, day) if day < puzzle.days else None
    if hop is None:
        return None
    if target == HOME:
        return hop.price
    stay = puzzle.stays[target - 1]
    onward = [
        _cheapest_from(puzzle, remaining[1:], target, day + nights)
        for nights in range(stay.min_nights, stay.max_nights + 1)
    ]
    reachable = [cost for cost in onward if cost is not None]
    return hop.price + min(reachable) if reachable else None


@pytest.mark.parametrize("seed", range(25))
def test_solver_matches_brute_force(seed):
    rng = random.Random(seed)
    stop_count = rng.randint(1, 4)
    days = rng.randint(8, 16)
    stays = [Stay(low := rng.randint(1, 3), low + rng.randint(0, 2)) for _ in range(stop_count)]
    leg = random_lookup(rng, stop_count, days, density=rng.choice([0.4, 0.8]))
    expected = brute_force(Puzzle(stays, days, leg))
    found = solve_chain(stays, days, leg)
    if expected is None:
        assert found == []
    else:
        assert found[0].total == pytest.approx(expected)


def test_itinerary_legs_respect_stay_bounds():
    def dearer_each_day(source: int, target: int, day: int) -> Leg:
        return Leg(100.0 + day, str(source), str(target), day)

    best = solve_chain([Stay(2, 3), Stay(4, 4)], 20, dearer_each_day)[0]
    gaps = [later.day - earlier.day for earlier, later in itertools.pairwise(best.legs)]
    stay_by_city = {1: (2, 3), 2: (4, 4)}
    for city, gap in zip(best.order, gaps, strict=True):
        low, high = stay_by_city[city]
        assert low <= gap <= high


def no_leg(source: int, target: int, day: int) -> None:
    return None


@pytest.mark.parametrize("stop_count", [0, MAX_STOPS + 1])
def test_a_chain_outside_the_bounds_on_stops_is_not_solved(stop_count):
    with pytest.raises(ValueError, match=f"a chain needs 1 to {MAX_STOPS} stops"):
        solve_chain([Stay(1, 2)] * stop_count, 10, no_leg)
