"""Builds chain problems from stored one-way fares and requests scans for missing legs."""

import hashlib
import json
from dataclasses import dataclass
from datetime import date, timedelta

from flighty.analysis.traffic import main_for_one_search
from flighty.app import App
from flighty.bags import carry_on_fee, price_with_bag
from flighty.chain.solver import HOME, Itinerary, Leg, Stay, solve_chain
from flighty.db import placeholders
from flighty.db.rows import Fare
from flighty.geo.groups import resolve_spec
from flighty.geo.zones import departure_zone
from flighty.links import booking_link
from flighty.providers import SearchRequest
from flighty.providers.google import airline_name
from flighty.scan import jobs
from flighty.trip import Trip

CHAIN_PRIORITY = 7.0
MAX_SCAN_JOBS = 900
Node = tuple[str, ...]
Hop = tuple[int, int, int]


class UnknownPlaceError(ValueError):
    """A place of the chain names no airport."""


@dataclass(frozen=True)
class ChainRequest:
    home_spec: str
    stop_specs: tuple[str, ...]
    stays: tuple[Stay, ...]
    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def tag(self) -> str:
        fingerprint = json.dumps([self.home_spec, self.stop_specs, str(self.start), str(self.end)])
        return "chain:" + hashlib.sha1(fingerprint.encode()).hexdigest()[:10]

    def day_of(self, depart_date: str) -> int:
        return (date.fromisoformat(depart_date) - self.start).days


@dataclass(frozen=True)
class Coverage:
    known: int
    needed: int


@dataclass(frozen=True)
class PlannedLeg:
    origin: str
    destination: str
    date: str
    price: float
    airline: str
    bag_fee: int
    stops: int | None
    duration_min: int | None
    via: str
    t_depart: str
    zone: str
    flight_numbers: str
    link: str


@dataclass(frozen=True)
class PlannedItinerary:
    total: float
    bag_fees: int
    order: list[str]
    legs: list[PlannedLeg]


@dataclass(frozen=True)
class ChainSolution:
    nodes: list[Node]
    coverage: Coverage
    itineraries: list[PlannedItinerary]
    progress: jobs.Progress
    tag: str


class CostTable:
    """The cheapest stored one-way for each pair of nodes and day of the chain."""

    def __init__(self, fares: dict[Hop, Fare]) -> None:
        self.fares = fares
        self._flown = {
            (fare.origin, fare.destination, day): fare for (_, _, day), fare in fares.items()
        }

    def get_leg(self, source: int, target: int, day: int) -> Leg | None:
        fare = self.fares.get((source, target, day))
        return Leg(price_with_bag(fare), fare.origin, fare.destination, day) if fare else None

    def fare_of(self, leg: Leg) -> Fare:
        return self._flown[(leg.origin, leg.destination, leg.day)]


def solve(app: App, request: ChainRequest) -> ChainSolution:
    nodes = _nodes(app, request)
    table = _cost_table(app, nodes, request)
    itineraries = solve_chain(list(request.stays), request.days, table.get_leg)
    needed = len(_ordered_pairs(len(nodes))) * request.days
    return ChainSolution(
        nodes=nodes,
        coverage=Coverage(known=len(table.fares), needed=needed),
        itineraries=[_planned(itinerary, table, request) for itinerary in itineraries],
        progress=jobs.progress(app.db, request.tag),
        tag=request.tag,
    )


def scan_missing_legs(app: App, request: ChainRequest) -> int:
    nodes = _nodes(app, request)
    table = _cost_table(app, nodes, request)
    max_stops = app.settings.get("trip.max_stops")
    missing = [
        (source, target, day)
        for source, target in _ordered_pairs(len(nodes))
        for day in range(request.days)
        if (source, target, day) not in table.fares
    ]
    scanned = missing[:MAX_SCAN_JOBS]
    searches = [
        SearchRequest(
            nodes[source],
            nodes[target],
            (request.start + timedelta(days=day)).isoformat(),
            "",
            max_stops,
        )
        for source, target, day in scanned
    ]
    jobs.enqueue_searches(app.db, searches, CHAIN_PRIORITY, request.tag)
    return len(scanned)


def _nodes(app: App, request: ChainRequest) -> list[Node]:
    specs = (request.home_spec, *request.stop_specs)
    nodes = [main_for_one_search(app.db, resolve_spec(app.index, spec).airports) for spec in specs]
    empty = [spec for spec, node in zip(specs, nodes, strict=True) if not node]
    if empty:
        raise UnknownPlaceError(f"no airports found for {', '.join(empty)}")
    return nodes


def _ordered_pairs(node_count: int) -> list[tuple[int, int]]:
    stops = range(1, node_count)
    outbound = [(HOME, stop) for stop in stops]
    inbound = [(stop, HOME) for stop in stops]
    between = [(source, target) for source in stops for target in stops if source != target]
    return outbound + between + inbound


def _cost_table(app: App, nodes: list[Node], request: ChainRequest) -> CostTable:
    """Reads every one-way between the nodes once and keeps the cheapest per pair and day."""
    cheapest: dict[Hop, Fare] = {}
    for fare in _one_ways_between(app, nodes, request):
        day = request.day_of(fare.depart_date)
        for source, target in _pairs_flown(nodes, fare):
            hop = (source, target, day)
            if hop not in cheapest or price_with_bag(fare) < price_with_bag(cheapest[hop]):
                cheapest[hop] = fare
    return CostTable(cheapest)


def _one_ways_between(app: App, nodes: list[Node], request: ChainRequest) -> list[Fare]:
    airports = sorted({code for node in nodes for code in node})
    return app.db.select(
        Fare,
        f"SELECT {Fare.columns()} FROM fare WHERE return_date = '' AND state != 'expired' "
        f"AND origin IN ({placeholders(airports)}) "
        f"AND destination IN ({placeholders(airports)}) "
        "AND depart_date BETWEEN ? AND ? ORDER BY origin, destination",
        (*airports, *airports, request.start.isoformat(), request.end.isoformat()),
    )


def _pairs_flown(nodes: list[Node], fare: Fare) -> list[tuple[int, int]]:
    """The pairs of different nodes that the fare connects."""
    sources = [position for position, node in enumerate(nodes) if fare.origin in node]
    targets = [position for position, node in enumerate(nodes) if fare.destination in node]
    return [(source, target) for source in sources for target in targets if source != target]


def _planned(itinerary: Itinerary, table: CostTable, request: ChainRequest) -> PlannedItinerary:
    legs = [_planned_leg(table.fare_of(leg)) for leg in itinerary.legs]
    return PlannedItinerary(
        total=sum(leg.price for leg in legs),
        bag_fees=sum(leg.bag_fee for leg in legs),
        order=[request.stop_specs[city - 1] for city in itinerary.order],
        legs=legs,
    )


def _planned_leg(fare: Fare) -> PlannedLeg:
    one_way = Trip(fare.origin, fare.destination, fare.depart_date)
    return PlannedLeg(
        origin=fare.origin,
        destination=fare.destination,
        date=fare.depart_date,
        price=fare.price,
        airline=airline_name(fare.carrier),
        bag_fee=carry_on_fee(fare.carrier, ""),
        stops=fare.stops,
        duration_min=fare.duration_min,
        via=fare.via,
        t_depart=fare.t_depart,
        zone=departure_zone(fare.origin, fare.depart_date),
        flight_numbers=fare.flight_numbers,
        link=booking_link(fare.link, one_way),
    )
