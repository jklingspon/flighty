"""Round trips made of two one-way tickets, from the stored fares each way."""

import heapq
from collections import defaultdict
from collections.abc import Callable, Iterator
from operator import attrgetter

from flighty.api import schemas
from flighty.api.boards import radar_fare
from flighty.app import App
from flighty.bags import price_with_bag
from flighty.clock import nights_between
from flighty.db.rows import Fare

PAIRS_SHOWN = 100
Pair = tuple[Fare, Fare]
City = tuple[str, str]


def cheapest_pairs(
    app: App, ways_out: list[Fare], ways_back: list[Fare], stay: tuple[int, int]
) -> list[schemas.OneWayPair]:
    """The cheapest way back for each way out and length of stay, out of the same city."""
    back_by_city = _by_city(app, ways_back, attrgetter("origin"))
    pairs = (
        (way_out, way_back)
        for way_out in ways_out
        for way_back in _fitting(
            back_by_city.get(_city(app, way_out.destination), []), way_out, stay
        )
    )
    return [_shown(app, pair) for pair in heapq.nsmallest(PAIRS_SHOWN, pairs, key=_cost)]


def cheapest_open_jaws(
    app: App, ways_out: list[Fare], ways_back: list[Fare], stay: tuple[int, int]
) -> list[schemas.OneWayPair]:
    """The cheapest trip for each two cities, where the way back leaves from the second one."""
    out_by_city = _by_city(app, ways_out, attrgetter("destination"))
    back_by_city = _by_city(app, ways_back, attrgetter("origin"))
    best_pairs = [
        _cheapest_fitting(to_first, from_second, stay)
        for first, to_first in out_by_city.items()
        for second, from_second in back_by_city.items()
        if first != second
    ]
    found = sorted((pair for pair in best_pairs if pair), key=_cost)
    return [_shown(app, pair) for pair in found[:PAIRS_SHOWN]]


def _by_city(app: App, fares: list[Fare], airport_of: Callable[[Fare], str]) -> dict[City, list]:
    """The fares of each city, cheapest first."""
    grouped = defaultdict(list)
    for fare in sorted(fares, key=price_with_bag):
        grouped[_city(app, airport_of(fare))].append(fare)
    return dict(grouped)


def _city(app: App, code: str) -> City:
    airport = app.index.get(code)
    return airport.country_code, airport.city


def _fitting(ways_back: list[Fare], way_out: Fare, stay: tuple[int, int]) -> Iterator[Fare]:
    """The cheapest fare of each date that makes a stay of an allowed length."""
    dates_used = set()
    for way_back in ways_back:
        nights = nights_between(way_out.depart_date, way_back.depart_date)
        if stay[0] <= nights <= stay[1] and way_back.depart_date not in dates_used:
            dates_used.add(way_back.depart_date)
            yield way_back


def _cheapest_fitting(
    ways_out: list[Fare], ways_back: list[Fare], stay: tuple[int, int]
) -> Pair | None:
    """Both lists are cheapest first, so a pair dearer than the best one ends the search."""
    best = None
    for way_out in ways_out:
        way_back = next(_fitting(ways_back, way_out, stay), None)
        if way_back and (best is None or _cost((way_out, way_back)) < _cost(best)):
            best = way_out, way_back
        if best and _cost((way_out, ways_back[0])) >= _cost(best):
            break
    return best


def _cost(pair: Pair) -> float:
    return sum(price_with_bag(fare) for fare in pair)


def _shown(app: App, pair: Pair) -> schemas.OneWayPair:
    way_out, way_back = pair
    return schemas.OneWayPair(
        way_out=radar_fare(app, way_out),
        way_back=radar_fare(app, way_back),
        nights=nights_between(way_out.depart_date, way_back.depart_date),
        price=sum(map(attrgetter("price"), pair)),
        price_with_bags=_cost(pair),
        gap_km=round(app.index.distance_km(way_out.destination, way_back.origin)),
    )
