"""Cheapest chain of one-way flights through a set of cities with bounded stays.

Exact dynamic programme over (visited cities, current city, arrival day).
"""

from collections.abc import Callable
from dataclasses import dataclass

HOME = 0
MAX_STOPS = 9


@dataclass(frozen=True)
class Stay:
    min_nights: int
    max_nights: int


@dataclass(frozen=True)
class Leg:
    price: float
    origin: str
    destination: str
    day: int


@dataclass(frozen=True)
class Itinerary:
    total: float
    order: tuple[int, ...]
    legs: tuple[Leg, ...]


LegLookup = Callable[[int, int, int], Leg | None]
State = tuple[int, int, int]


def solve_chain(stays: list[Stay], days: int, leg: LegLookup, limit: int = 5) -> list[Itinerary]:
    """Best itinerary per visiting order, cheapest first. City i is stays[i - 1]."""
    if not 1 <= len(stays) <= MAX_STOPS:
        raise ValueError(f"a chain needs 1 to {MAX_STOPS} stops")
    reached = _first_arrivals(len(stays), days, leg)
    for size in range(1, len(stays)):
        _extend(reached, size, stays, days, leg)
    finished = _closings(reached, stays, days, leg)
    return _best_per_order(finished, limit)


def _first_arrivals(stop_count: int, days: int, leg: LegLookup) -> dict[State, tuple]:
    reached: dict[State, tuple] = {}
    for city in range(1, stop_count + 1):
        for day in range(days):
            outbound = leg(HOME, city, day)
            if outbound:
                reached[(1 << (city - 1), city, day)] = (outbound.price, None, outbound)
    return reached


def _extend(
    reached: dict[State, tuple], size: int, stays: list[Stay], days: int, leg: LegLookup
) -> None:
    frontier = [state for state in reached if state[0].bit_count() == size]
    for state in frontier:
        visited, city, _ = state
        cost_so_far = reached[state][0]
        for next_city in range(1, len(stays) + 1):
            if visited & (1 << (next_city - 1)):
                continue
            for hop in _departures(state, stays[city - 1], days, next_city, leg):
                target = (visited | (1 << (next_city - 1)), next_city, hop.day)
                candidate = cost_so_far + hop.price
                if target not in reached or candidate < reached[target][0]:
                    reached[target] = (candidate, state, hop)


def _departures(state: State, stay: Stay, days: int, next_city: int, leg: LegLookup) -> list[Leg]:
    _, city, arrival_day = state
    last_day = min(arrival_day + stay.max_nights, days - 1)
    hops = [leg(city, next_city, day) for day in range(arrival_day + stay.min_nights, last_day + 1)]
    return [hop for hop in hops if hop]


def _closings(
    reached: dict[State, tuple], stays: list[Stay], days: int, leg: LegLookup
) -> list[Itinerary]:
    everything = (1 << len(stays)) - 1
    finished = []
    for state, (cost_so_far, _, _) in reached.items():
        if state[0] != everything:
            continue
        flights_home = _departures(state, stays[state[1] - 1], days, HOME, leg)
        finished += [_trace(reached, state, hop, cost_so_far + hop.price) for hop in flights_home]
    return finished


def _trace(reached: dict[State, tuple], state: State, closing: Leg, total: float) -> Itinerary:
    legs = [closing]
    order = []
    cursor: State | None = state
    while cursor is not None:
        _, previous, hop = reached[cursor]
        legs.append(hop)
        order.append(cursor[1])
        cursor = previous
    return Itinerary(total=total, order=tuple(reversed(order)), legs=tuple(reversed(legs)))


def _best_per_order(finished: list[Itinerary], limit: int) -> list[Itinerary]:
    best: dict[tuple[int, ...], Itinerary] = {}
    for itinerary in finished:
        current = best.get(itinerary.order)
        if current is None or itinerary.total < current.total:
            best[itinerary.order] = itinerary
    return sorted(best.values(), key=lambda itinerary: itinerary.total)[:limit]
