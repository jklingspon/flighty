"""The search view: stored fares that fit a filter, and live searches of what is missing."""

import random
import zlib

from fastapi import HTTPException

from flighty.alerts.rules import WatchRule
from flighty.alerts.trip_limits import WEEKDAYS, TripLimits
from flighty.analysis.traffic import busiest_for_one_search
from flighty.api import requests, schemas
from flighty.api.boards import radar_fare
from flighty.app import App
from flighty.clock import SECONDS_PER_DAY, now, today
from flighty.db import placeholders
from flighty.db.rows import Fare
from flighty.geo.groups import enabled_airports, resolve_places
from flighty.providers import LIVE_SOURCE, SearchRequest
from flighty.scan import hunts, jobs
from flighty.scan.hunts import Cell
from flighty.trip import KIND_SQL

BAD_REQUEST = 400
FARES_SHOWN = 500
LIVE_SEARCHES_PER_REQUEST = 40
PRICE_IS_FRESH_FOR_S = SECONDS_PER_DAY
NIGHTS = "julianday(return_date) - julianday(depart_date)"
LIMITS = {
    "depart_from": "depart_date >= ?",
    "depart_to": "depart_date <= ?",
    "min_nights": f"(return_date = '' OR {NIGHTS} >= ?)",
    "max_nights": f"(return_date = '' OR {NIGHTS} <= ?)",
    "max_price": "price <= ?",
    "max_stops": "stops <= ?",
    "max_hours": "duration_min <= 60 * ?",
}
ONE_ROW_PER = {
    "date": "origin, destination, depart_date, return_date",
    "destination": "destination",
}
SUNDAY_FIRST = ("sun", *WEEKDAYS[:-1])
Condition = tuple[str, list]


def find_fares(app: App, wanted: requests.FareFilter) -> schemas.FareSearch:
    """The cheapest stored fares that fit, with the count of all that do."""
    conditions = _conditions(app, wanted)
    where = " AND ".join(clause for clause, _ in conditions)
    values = [value for _, bound in conditions for value in bound]
    cheapest = (
        f"SELECT {Fare.columns()} FROM (SELECT {Fare.columns()}, ROW_NUMBER() OVER "
        f"(PARTITION BY {ONE_ROW_PER[wanted.per]} ORDER BY price) AS price_rank "
        f"FROM fare WHERE {where}) WHERE price_rank = 1"
    )
    fares = app.db.select(Fare, f"{cheapest} ORDER BY price LIMIT ?", (*values, FARES_SHOWN))
    return schemas.FareSearch(
        total=app.db.scalar(f"SELECT COUNT(*) FROM ({cheapest})", values),
        fares=[radar_fare(app, fare) for fare in fares],
        progress=jobs.progress(app.db, _tag(wanted)),
    )


def enqueue_live_searches(app: App, wanted: requests.FareFilter) -> int:
    """Prices a random part of the unpriced dates, so that asking again covers more of them."""
    if not wanted.destinations.strip():
        raise HTTPException(BAD_REQUEST, "name a destination to search live")
    if jobs.is_queued(app.db, _tag(wanted)):
        return 0
    trip = _as_rule(app, wanted)
    priced = _freshly_priced(app, trip)
    unpriced = [cell for cell in hunts.coarse_cells(trip, app.settings) if cell not in priced]
    chosen = random.sample(unpriced, min(len(unpriced), LIVE_SEARCHES_PER_REQUEST))
    origins = busiest_for_one_search(app.db, trip.origins, "origin")
    destinations = busiest_for_one_search(app.db, trip.destinations, "destination")
    searches = [
        SearchRequest(origins, destinations, depart_date, return_date, trip.max_stops)
        for depart_date, return_date in sorted(chosen)
    ]
    jobs.enqueue_searches(app.db, searches, jobs.REQUESTED_PRIORITY, _tag(wanted))
    return len(searches)


def _conditions(app: App, wanted: requests.FareFilter) -> list[Condition]:
    conditions: list[Condition] = [
        ("state != 'expired'", []),
        ("depart_date >= ?", [today().isoformat()]),
        _is_one_of("origin", _origins(app, wanted)),
    ]
    if wanted.destinations.strip():
        conditions.append(_is_one_of("destination", _airports(app, wanted.destinations)))
    if wanted.trip != "any":
        conditions.append((f"{KIND_SQL} = ?", [wanted.trip]))
    if wanted.weekdays:
        days = [str(SUNDAY_FIRST.index(day)) for day in wanted.weekdays.split(", ")]
        conditions.append(_is_one_of("strftime('%w', depart_date)", days))
    limits = wanted.model_dump(mode="json", include=set(LIMITS), exclude_none=True)
    return conditions + [(LIMITS[field], [limit]) for field, limit in limits.items()]


def _is_one_of(expression: str, accepted: list[str]) -> Condition:
    return f"{expression} IN ({placeholders(accepted)})", accepted


def _origins(app: App, wanted: requests.FareFilter) -> list[str]:
    if wanted.origins.strip():
        return _airports(app, wanted.origins)
    return enabled_airports(app.db, app.index, "origin")


def _airports(app: App, places: str) -> list[str]:
    found = resolve_places(app.db, app.index, places)
    if found.unresolved:
        raise HTTPException(BAD_REQUEST, f"unknown place: {', '.join(found.unresolved)}")
    return list(found.airports)


def _as_rule(app: App, wanted: requests.FareFilter) -> WatchRule:
    """The filter as a watch rule, whose hunt decides which dates are worth a search."""
    most_stops = app.settings.get("trip.max_stops")
    return WatchRule(
        id=0,
        name="",
        origins=frozenset(_origins(app, wanted)),
        destinations=frozenset(_airports(app, wanted.destinations)),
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


def _freshly_priced(app: App, trip: WatchRule) -> set[Cell]:
    rows = app.db.query(
        "SELECT DISTINCT depart_date, return_date FROM fare WHERE source = ? AND last_seen >= ? "
        f"AND origin IN ({placeholders(trip.origins)}) "
        f"AND destination IN ({placeholders(trip.destinations)})",
        (LIVE_SOURCE, now() - PRICE_IS_FRESH_FOR_S, *trip.origins, *trip.destinations),
    )
    return {(row["depart_date"], row["return_date"]) for row in rows}


def _tag(wanted: requests.FareFilter) -> str:
    asked = wanted.model_dump_json(exclude={"per"})
    return f"search:{zlib.crc32(asked.encode()):08x}"
