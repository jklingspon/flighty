"""Live searches for the search view: whole areas through Kiwi, then single dates on Google."""

import math
import random
import zlib
from dataclasses import dataclass, replace
from datetime import date, timedelta
from itertools import batched, product

from fastapi import HTTPException

from flighty.alerts.rules import WatchRule
from flighty.alerts.trip_limits import WEEKDAYS, TripLimits
from flighty.analysis.traffic import main_airports_first, main_for_one_search
from flighty.api import requests
from flighty.api.places import BAD_REQUEST, places_named, places_named_or_home
from flighty.app import App
from flighty.clock import SECONDS_PER_DAY, days_from_today, now, today, today_in_utc
from flighty.db import placeholders
from flighty.geo.groups import Resolution
from flighty.providers import LIVE_SOURCE, AreaRequest, SearchRequest
from flighty.scan import hunts, jobs
from flighty.scan.hunts import Cell
from flighty.trip import KIND_SQL, ONE_WAY, ROUND_TRIP

MOST_AREA_SEARCHES = 30
MOST_DATE_SEARCHES = 20
DAYS_COVERED = 7
MOST_ROUTES_LISTED = 4
MOST_LISTINGS = 8
RECHECKED_PER_LEG = 4
DAYS_PER_AREA_SEARCH = 30
CODES_PER_AREA = 15
PRICE_IS_FRESH_FOR_S = SECONDS_PER_DAY
LONGEST_STAY_PAIRED = 30
Period = tuple[date, date]


@dataclass(frozen=True)
class Leg:
    """One flight to price, or a round trip when it has a range of nights."""

    origin: str
    destination: str
    period: Period
    nights: tuple[int, int] | None = None

    def search(self, period: Period, max_stops: int, per_city: bool = False) -> AreaRequest:
        first, last = (day.isoformat() for day in period)
        return AreaRequest(
            self.origin,
            self.destination,
            first,
            last,
            self.nights,
            max_stops,
            per_city=per_city,
        )


def tag_of(wanted: requests.FareFilter) -> str:
    asked = wanted.model_dump_json(exclude={"per"})
    return f"{jobs.REQUESTED_TAG_PREFIX}{zlib.crc32(asked.encode()):08x}"


def enqueue(app: App, wanted: requests.FareFilter) -> int:
    """Queues the searches of one filter in place of those still waiting for an earlier one."""
    if not wanted.destinations.strip():
        raise HTTPException(BAD_REQUEST, "name a destination to search live")
    origins = places_named_or_home(app, wanted.origins)
    destinations = places_named(app, wanted.destinations)
    tag = tag_of(wanted)
    if jobs.is_queued(app.db, tag):
        return 0
    trip = _as_rule(app, wanted, origins, destinations)
    period = _period(app, wanted)
    areas = _area_searches(app, trip, _areas(app, origins), _areas(app, destinations), period)
    outdated = _outdated_favourites(app, trip, period)
    first_days = _first_days(trip, period)
    nearest = _nearest_searches(app, trip, first_days)
    dates = [search for search in _date_searches(app, trip, period) if search not in nearest]
    listings = _listings(app, trip, first_days)
    with app.db.transaction():
        jobs.drop_queued(app.db, jobs.REQUESTED_TAG_PREFIX)
        jobs.enqueue_area_searches(app.db, areas, tag)
        jobs.enqueue_day_listings(app.db, listings, tag)
        jobs.enqueue_searches(app.db, nearest, jobs.NEAREST_PRIORITY, tag)
        jobs.enqueue_searches(app.db, outdated, jobs.CONFIRM_PRIORITY, tag)
        jobs.enqueue_searches(app.db, dates, jobs.REQUESTED_PRIORITY, tag)
    return len(areas) + len(listings) + len(nearest) + len(outdated) + len(dates)


def _as_rule(
    app: App, wanted: requests.FareFilter, origins: Resolution, destinations: Resolution
) -> WatchRule:
    """The filter as a watch rule, which knows the dates that fit it."""
    most_stops = app.settings.get("trip.max_stops")
    return WatchRule(
        id=0,
        name="",
        origins=frozenset(origins.airports),
        destinations=frozenset(destinations.airports),
        trip=wanted.trip,
        depart_from=wanted.depart_from.isoformat() if wanted.depart_from else "",
        depart_to=wanted.depart_to.isoformat() if wanted.depart_to else "",
        min_nights=wanted.min_nights or 0,
        max_nights=wanted.max_nights or requests.DEFAULT_MAX_NIGHTS,
        max_price=wanted.max_price or 0,
        max_stops=most_stops if wanted.max_stops is None else wanted.max_stops,
        limits=TripLimits(
            weekdays=frozenset(WEEKDAYS.index(day) for day in wanted.weekdays.split(", ") if day)
        ),
    )


def _period(app: App, wanted: requests.FareFilter) -> Period:
    """From today on, since a trip asked for by hand may leave sooner than the scans look."""
    last = wanted.depart_to or days_from_today(app.settings.get("trip.horizon_days"))
    return max(wanted.depart_from or today(), today()), last


def _areas(app: App, places: Resolution) -> list[str]:
    """Whole countries and continents by name, and the other airports in lists."""
    ranked = main_airports_first(app.db, places.loose_codes)
    return [*places.areas, *(",".join(codes) for codes in batched(ranked, CODES_PER_AREA))]


def _area_searches(
    app: App, trip: WatchRule, origins: list[str], destinations: list[str], period: Period
) -> list[AreaRequest]:
    """The whole period of each leg first, for a quick answer, then one part after the other.

    Kiwi counts days in UTC and refuses a period that starts before its own today.
    """
    first, last = max(period[0], today_in_utc()), period[1]
    if first > last:
        return []
    legs = [
        leg
        for origin, destination in product(origins, destinations)
        for leg in _legs(trip, origin, destination, (first, last))
    ]
    overview = [
        leg.search(leg.period, most_stops)
        for leg in legs
        for most_stops in _stop_limits(leg.period, trip.max_stops)
    ]
    by_city = [
        leg.search(leg.period, trip.max_stops, per_city=True)
        for leg in legs
        if leg.destination not in app.index
    ]
    parts_per_leg = (MOST_AREA_SEARCHES - len(overview + by_city)) // len(legs)
    in_parts = [
        leg.search(part, trip.max_stops)
        for leg in legs
        for part in _parts(leg.period, parts_per_leg)
    ]
    return list(dict.fromkeys(overview + by_city + in_parts))[:MOST_AREA_SEARCHES]


def is_one_day(period: Period) -> bool:
    return period[0] == period[1]


def _stop_limits(period: Period, most_stops: int) -> list[int]:
    """Kiwi answers with 15 trips, so one day is also asked for its flights with fewer stops."""
    return [*range(most_stops, -1, -1)] if is_one_day(period) else [most_stops]


def _first_days(trip: WatchRule, period: Period) -> list[str]:
    """The first days of the period on the chosen weekdays."""
    first, last = period
    length = min((last - first).days + 1, DAYS_COVERED)
    days = [first + timedelta(days=offset) for offset in range(length)]
    weekdays = trip.limits.weekdays
    return [day.isoformat() for day in days if not weekdays or day.weekday() in weekdays]


def _nearest_searches(app: App, trip: WatchRule, days: list[str]) -> list[SearchRequest]:
    """Every flight out on the first days, which a search for the cheapest dates passes over."""
    origins = main_for_one_search(app.db, trip.origins)
    destinations = main_for_one_search(app.db, trip.destinations)
    return [SearchRequest(origins, destinations, day, "", trip.max_stops) for day in days]


def _listings(app: App, trip: WatchRule, days: list[str]) -> list[jobs.Listing]:
    """Several routes for a few days, or the busiest route alone for a week."""
    if not days:
        return []
    most_routes = min(MOST_ROUTES_LISTED, MOST_LISTINGS // len(days))
    routes = _busiest_routes(app, trip)[:most_routes]
    return [jobs.Listing(*route, day) for route in routes for day in days]


def _busiest_routes(app: App, trip: WatchRule) -> list[tuple[str, str]]:
    """Routes between the main airports, those with the most known flights first."""
    origins = main_for_one_search(app.db, trip.origins)
    destinations = main_for_one_search(app.db, trip.destinations)
    rows = app.db.query(
        "SELECT origin, destination, COUNT(*) AS n FROM flight "
        f"WHERE origin IN ({placeholders(origins)}) "
        f"AND destination IN ({placeholders(destinations)}) GROUP BY origin, destination",
        (*origins, *destinations),
    )
    known_flights = {(row["origin"], row["destination"]): row["n"] for row in rows}
    routes = list(product(origins, destinations))
    return sorted(routes, key=lambda route: -known_flights.get(route, 0))


def _legs(trip: WatchRule, origin: str, destination: str, period: Period) -> list[Leg]:
    """A trip with a return is priced on one ticket and on two one-way tickets."""
    way_out = Leg(origin, destination, period)
    if trip.trip == ONE_WAY:
        return [way_out]
    fewest = max(trip.min_nights, 1)
    first, last = period
    longest_shift = min(trip.max_nights, LONGEST_STAY_PAIRED)
    back_period = first + timedelta(days=fewest), last + timedelta(days=longest_shift)
    return [
        Leg(origin, destination, period, (fewest, trip.max_nights)),
        way_out,
        Leg(destination, origin, back_period),
    ]


def _parts(period: Period, most: int) -> list[Period]:
    """The period in equal parts of about a month, or longer ones when there would be too many."""
    first, last = period
    days = (last - first).days + 1
    count = min(most, math.ceil(days / DAYS_PER_AREA_SEARCH))
    starts = [first + timedelta(days=days * number // count) for number in range(count)]
    ends = [start - timedelta(days=1) for start in starts[1:]] + [last]
    return list(zip(starts, ends, strict=False))


def _date_searches(app: App, trip: WatchRule, period: Period) -> list[SearchRequest]:
    """A random part of the unpriced dates, so that asking again covers more of them."""
    priced = _freshly_priced(app, trip)
    unpriced = [cell for cell in hunts.cells_between(trip, *period) if cell not in priced]
    chosen = random.sample(unpriced, min(len(unpriced), MOST_DATE_SEARCHES))
    origins = main_for_one_search(app.db, trip.origins)
    destinations = main_for_one_search(app.db, trip.destinations)
    return [
        SearchRequest(origins, destinations, depart_date, return_date, trip.max_stops)
        for depart_date, return_date in sorted(chosen)
    ]


def _outdated_favourites(app: App, trip: WatchRule, period: Period) -> list[SearchRequest]:
    """The cheapest stored fares of each leg again when their price is more than a day old."""
    out_and_there = (trip.origins, trip.destinations)
    if trip.trip == ONE_WAY:
        return _outdated(app, trip, (*out_and_there, ONE_WAY), period)
    first, last = period
    any_day = replace(trip, depart_from="", depart_to="", limits=TripLimits())
    back_period = first, last + timedelta(days=LONGEST_STAY_PAIRED)
    return [
        *_outdated(app, trip, (*out_and_there, ROUND_TRIP), period),
        *_outdated(app, trip, (*out_and_there, ONE_WAY), period),
        *_outdated(app, any_day, (trip.destinations, trip.origins, ONE_WAY), back_period),
    ]


def _outdated(
    app: App, trip: WatchRule, leg: tuple[frozenset[str], frozenset[str], str], period: Period
) -> list[SearchRequest]:
    origins, destinations, kind = leg
    rows = app.db.query(
        "SELECT origin, destination, depart_date, return_date, last_seen FROM fare "
        f"WHERE state != 'expired' AND {KIND_SQL} = ? AND depart_date BETWEEN ? AND ? "
        f"AND origin IN ({placeholders(origins)}) "
        f"AND destination IN ({placeholders(destinations)}) ORDER BY price",
        (kind, *(day.isoformat() for day in period), *origins, *destinations),
    )
    fitting = [row for row in rows if trip.allows_dates(row["depart_date"], row["return_date"])]
    t_fresh = now() - PRICE_IS_FRESH_FOR_S
    return [
        SearchRequest(
            (row["origin"],),
            (row["destination"],),
            row["depart_date"],
            row["return_date"],
            trip.max_stops,
        )
        for row in fitting[:RECHECKED_PER_LEG]
        if row["last_seen"] < t_fresh
    ]


def _freshly_priced(app: App, trip: WatchRule) -> set[Cell]:
    rows = app.db.query(
        "SELECT DISTINCT depart_date, return_date FROM fare WHERE source = ? AND last_seen >= ? "
        f"AND origin IN ({placeholders(trip.origins)}) "
        f"AND destination IN ({placeholders(trip.destinations)})",
        (LIVE_SOURCE, now() - PRICE_IS_FRESH_FOR_S, *trip.origins, *trip.destinations),
    )
    return {(row["depart_date"], row["return_date"]) for row in rows}
