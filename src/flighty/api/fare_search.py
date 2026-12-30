"""The search view: stored fares that fit a filter."""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from flighty.alerts.trip_limits import WEEKDAYS
from flighty.api import live_search, requests, schemas
from flighty.api.boards import radar_fare
from flighty.api.one_way_pairs import cheapest_open_jaws, cheapest_pairs
from flighty.api.places import places_named, places_named_or_home
from flighty.app import App
from flighty.clock import today
from flighty.db import placeholders
from flighty.db.rows import Fare
from flighty.providers import LIVE_SOURCE
from flighty.scan import flight_log, jobs
from flighty.trip import ECONOMY, KIND_SQL, ONE_WAY

FARES_SHOWN = 2000
WAYS_OUT_PAIRED = 300
ONE_WAYS_READ = 5000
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
TRIP = "origin, destination, depart_date, return_date"
FLIGHTS_WITH_FARES = (
    f"(SELECT {Fare.columns()} FROM fare UNION ALL "
    f"SELECT {TRIP}, last_price, stops, carrier, duration_min, via, cabin, t_depart, "
    "flight_numbers, link, source, first_seen, last_seen, NULL, NULL, 'live' FROM flight "
    f"WHERE cabin = '{ECONOMY}' AND last_seen > unixepoch() - {flight_log.SEEN_WITHIN_S})"
)
SUNDAY_FIRST = ("sun", *WEEKDAYS[:-1])
Condition = tuple[str, list]


@dataclass(frozen=True)
class Listing:
    """One row for each group of fares that share the given columns."""

    fares: str
    one_row_per: str
    first_in_row: str = "price"


LISTINGS = {
    "date": Listing("fare", TRIP),
    "destination": Listing("fare", "destination"),
    "flight": Listing(FLIGHTS_WITH_FARES, f"{TRIP}, flight_numbers", "last_seen DESC, price"),
}


@dataclass(frozen=True)
class Sides:
    """The airports to leave from and to land at. No airport to land at means anywhere."""

    origins: tuple[str, ...]
    destinations: tuple[str, ...]


def find_fares(app: App, wanted: requests.FareFilter) -> schemas.FareSearch:
    """The cheapest stored fares that fit, with the count of all that do."""
    sides = _sides(app, wanted)
    cheapest, values = _cheapest_per_row(sides, wanted)
    fares = app.db.select(Fare, f"{cheapest} ORDER BY price LIMIT ?", (*values, FARES_SHOWN))
    pairs, open_jaws = _on_two_one_ways(app, sides, wanted)
    return schemas.FareSearch(
        total=app.db.scalar(f"SELECT COUNT(*) FROM ({cheapest})", values),
        fares=[radar_fare(app, fare) for fare in _scored(app, fares)],
        one_way_pairs=pairs,
        open_jaws=open_jaws,
        progress=jobs.progress(app.db, live_search.tag_of(wanted)),
        google_paused_until=_google_paused_until(app),
    )


def _scored(app: App, fares: list[Fare]) -> list[Fare]:
    return [
        replace(fare, expected=score.expected, z=score.z)
        for fare, score in zip(fares, app.scorer.score_quotes(fares), strict=True)
    ]


def _sides(app: App, wanted: requests.FareFilter) -> Sides:
    destinations = wanted.destinations.strip()
    return Sides(
        origins=places_named_or_home(app, wanted.origins).airports,
        destinations=places_named(app, destinations).airports if destinations else (),
    )


def _on_two_one_ways(
    app: App, sides: Sides, wanted: requests.FareFilter
) -> tuple[list[schemas.OneWayPair], list[schemas.OneWayPair]]:
    """The trips that fly back from the city they landed in, and those from another one."""
    if wanted.trip == ONE_WAY or not sides.destinations:
        return [], []
    back_sides = Sides(origins=sides.destinations, destinations=sides.origins)
    any_day = {"depart_to": None, "weekdays": ""}
    ways_out = _one_ways(app, sides, wanted)
    ways_back = _one_ways(app, back_sides, wanted.model_copy(update=any_day))
    stay = (wanted.min_nights or 1, wanted.max_nights or requests.DEFAULT_MAX_NIGHTS)
    pairs = cheapest_pairs(app, ways_out[:WAYS_OUT_PAIRED], ways_back, stay)
    open_jaws = cheapest_open_jaws(app, ways_out, ways_back, stay)
    return _affordable(pairs, wanted.max_price), _affordable(open_jaws, wanted.max_price)


def _affordable(pairs: list[schemas.OneWayPair], most: float | None) -> list[schemas.OneWayPair]:
    return [pair for pair in pairs if most is None or pair.price <= most]


def _one_ways(app: App, sides: Sides, wanted: requests.FareFilter) -> list[Fare]:
    one_way = wanted.model_copy(update={"trip": ONE_WAY, "max_price": None, "per": "date"})
    cheapest, values = _cheapest_per_row(sides, one_way)
    return app.db.select(Fare, f"{cheapest} ORDER BY price LIMIT ?", (*values, ONE_WAYS_READ))


def _cheapest_per_row(sides: Sides, wanted: requests.FareFilter) -> tuple[str, list]:
    """The query of the cheapest fitting fare per listed row, with its bound values."""
    conditions = _conditions(sides, wanted)
    where = " AND ".join(clause for clause, _ in conditions)
    listing = LISTINGS[wanted.per]
    query = (
        f"SELECT {Fare.columns()} FROM (SELECT {Fare.columns()}, ROW_NUMBER() OVER "
        f"(PARTITION BY {listing.one_row_per} ORDER BY {listing.first_in_row}) AS place "
        f"FROM {listing.fares} WHERE {where}) WHERE place = 1"
    )
    return query, [value for _, bound in conditions for value in bound]


def _conditions(sides: Sides, wanted: requests.FareFilter) -> list[Condition]:
    conditions: list[Condition] = [
        ("state != 'expired'", []),
        ("depart_date >= ?", [today().isoformat()]),
        _is_one_of("origin", sides.origins),
    ]
    if sides.destinations:
        conditions.append(_is_one_of("destination", sides.destinations))
    if wanted.trip != "any":
        conditions.append((f"{KIND_SQL} = ?", [wanted.trip]))
    if wanted.weekdays:
        days = [str(SUNDAY_FIRST.index(day)) for day in wanted.weekdays.split(", ")]
        conditions.append(_is_one_of("strftime('%w', depart_date)", days))
    limits = wanted.model_dump(mode="json", include=set(LIMITS), exclude_none=True)
    return conditions + [(LIMITS[field], [limit]) for field, limit in limits.items()]


def _is_one_of(expression: str, accepted: Sequence[str]) -> Condition:
    return f"{expression} IN ({placeholders(accepted)})", list(accepted)


def _google_paused_until(app: App) -> int:
    """When Google searches go on after a refusal, or 0 while they are not paused."""
    throttle = app.throttles[LIVE_SOURCE]
    return int(throttle.blocked_until) if throttle.is_blocked else 0
