"""Round trips made of two one-way tickets, from the stored fares each way."""

import heapq
from collections import defaultdict
from collections.abc import Iterator
from operator import attrgetter

from flighty.api import schemas
from flighty.api.boards import radar_fare
from flighty.app import App
from flighty.bags import price_with_bag
from flighty.clock import nights_between
from flighty.db.rows import Fare

PAIRS_SHOWN = 100
Pair = tuple[Fare, Fare]


def cheapest_pairs(
    app: App, ways_out: list[Fare], ways_back: list[Fare], stay: tuple[int, int]
) -> list[schemas.OneWayPair]:
    """The cheapest way back for each way out and length of stay, out of the same city."""
    back_by_city = defaultdict(list)
    for way_back in sorted(ways_back, key=price_with_bag):
        back_by_city[_city(app, way_back.origin)].append(way_back)
    pairs = (
        (way_out, way_back)
        for way_out in ways_out
        for way_back in _fitting(back_by_city[_city(app, way_out.destination)], way_out, stay)
    )
    return [_shown(app, pair) for pair in heapq.nsmallest(PAIRS_SHOWN, pairs, key=_cost)]


def _city(app: App, code: str) -> tuple[str, str]:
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
    )
