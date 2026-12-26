"""Why a published deal to a place of interest was found late or missed.

The probe log shows which sweep slot or scan arm last priced the place before the post, and the
observations show whether a fare was seen and passed over.
"""

import re
from dataclasses import dataclass
from operator import attrgetter

from flighty.analysis.recall import EARLIER_S, FOUND_FIRST, LATER_S, Judgement, judgements
from flighty.app import App
from flighty.bags import CARRY_ON_FEE_SQL
from flighty.clock import now
from flighty.db import Database, named, placeholders, upsert_into
from flighty.db.rows import RecallCause, StoredTip
from flighty.geo import CONTINENT_NAMES
from flighty.geo.groups import ANYWHERE, enabled_airports
from flighty.providers import ECONOMY, area_label, probed_shape
from flighty.trip import KIND_SQL, ONE_WAY, ROUND_TRIP, kind_of

BEFORE_THE_LOG = "posted before the probe log begins"
SEEN_NOT_A_DEAL = "seen, scored as not a deal"
FARE_NOT_SHOWN = "priced, the published fare did not show"
SLOT_STALE = "the covering slot last ran too long before the post"
SLOT_NEVER_RAN = "no covering slot had run"
SENTINEL = "sentinel"
PRICE_SLACK = 0.15
MONTH_CHARS = 7
TRIP_WORDING = {
    ROUND_TRIP: re.compile(r"(?i:round.?trip)|\bRT\b"),
    ONE_WAY: re.compile(r"(?i:one.?way)|\bOW\b"),
}
STORE_CAUSE = upsert_into(RecallCause.TABLE, RecallCause.column_names(), key=("tip_id",))
SWEEPS_UNTIL = (
    "SELECT at, provider, purpose, label FROM probe_log "
    "WHERE at <= ? AND ok = 1 AND purpose IN ('scan', 'sentinel') ORDER BY at DESC"
)
CHEAPEST_SEEN = (
    f"SELECT origin, destination, {KIND_SQL} AS kind, MIN(price + {CARRY_ON_FEE_SQL}) AS price "
    "FROM observation "
    "WHERE origin IN ({origins}) AND destination IN ({destinations}) "
    "AND seen_at BETWEEN ? AND ? GROUP BY origin, destination, kind"
)


@dataclass(frozen=True)
class Sweep:
    """One successful run of a sentinel slot or a scan arm, as the probe log has it."""

    at: int
    provider: str
    purpose: str
    label: str

    @property
    def cover(self) -> str:
        """The slot or arm that ran: its lane, route and cabin or month and trip type."""
        shape = probed_shape(self.label)
        if self.purpose == SENTINEL:
            return f"{SENTINEL} {shape.route} {shape.cabin}"
        month = shape.depart_date[:MONTH_CHARS]
        return f"{self.provider} {shape.route} {month} {kind_of(shape.return_date)}"


@dataclass(frozen=True)
class PublishedTrip:
    """What a published deal says about its trip. The trip type is empty when it names none."""

    origins: tuple[str, ...]
    destinations: tuple[str, ...]
    regions: frozenset[str]
    areas: frozenset[str]
    trip: str


@dataclass(frozen=True)
class SeenFare:
    origin: str
    destination: str
    kind: str
    price: float

    @property
    def route(self) -> tuple[str, str, str]:
        return (self.origin, self.destination, self.kind)


@dataclass(frozen=True)
class Sighting:
    """A price seen for the published route, with its distance from the usual price."""

    price: float
    z: float


def record_causes(app: App) -> int:
    """Stores why each late or missed deal was not found first, and returns how many it judged."""
    cases = _open_cases(app.db)
    if not cases:
        return 0
    t_log_start = app.db.scalar("SELECT MIN(at) FROM probe_log")
    t_last_post = max(case.tip.published_at for case in cases)
    sweeps = app.db.select(Sweep, SWEEPS_UNTIL, (t_last_post,))
    causes = [_cause(app, case, sweeps, t_log_start) for case in cases]
    app.db.executemany(STORE_CAUSE, [named(cause) for cause in causes])
    return len(causes)


def trip_type(title: str) -> str:
    named_kinds = [kind for kind, wording in TRIP_WORDING.items() if wording.search(title)]
    return named_kinds[0] if len(named_kinds) == 1 else ""


def _open_cases(db: Database) -> list[Judgement]:
    """The late and missed deals with no stored cause, or whose outcome can still change."""
    judged = {row["tip_id"] for row in db.query("SELECT tip_id FROM recall_cause")}
    t_settled = now() - LATER_S
    return [
        case
        for case in judgements(db)
        if case.outcome != FOUND_FIRST
        and (case.tip.id not in judged or case.tip.published_at > t_settled)
    ]


def _cause(app: App, case: Judgement, sweeps: list[Sweep], t_log_start: int | None) -> RecallCause:
    tip = case.tip
    if t_log_start is None or tip.published_at < t_log_start:
        return _judged(tip, BEFORE_THE_LOG)
    published = _published_trip(app, tip)
    last_sweep = _last_covering_sweep(published, sweeps, tip.published_at)
    t_search_ended = case.detected_at or tip.published_at + LATER_S
    seen = _most_underpriced_seen(app, published, tip.published_at - EARLIER_S, t_search_ended)
    cover_age_s = tip.published_at - last_sweep.at if last_sweep else None
    return RecallCause(
        tip_id=tip.id,
        trip=published.trip,
        cover=last_sweep.cover if last_sweep else _expected_cover(app, published),
        cover_age_s=cover_age_s,
        seen_price=seen.price if seen else None,
        seen_z=seen.z if seen else None,
        cause=_named_cause(tip, seen, cover_age_s),
        judged_at=now(),
    )


def _judged(tip: StoredTip, cause: str) -> RecallCause:
    return RecallCause(tip.id, trip_type(tip.title), "", None, None, None, cause, now())


def _named_cause(tip: StoredTip, seen: Sighting | None, cover_age_s: int | None) -> str:
    if seen is not None:
        return SEEN_NOT_A_DEAL if _matches_published_price(tip, seen) else FARE_NOT_SHOWN
    if cover_age_s is None:
        return SLOT_NEVER_RAN
    return SLOT_STALE if cover_age_s > EARLIER_S else FARE_NOT_SHOWN


def _matches_published_price(tip: StoredTip, seen: Sighting) -> bool:
    return tip.price is None or seen.price <= tip.price * (1 + PRICE_SLACK)


def _published_trip(app: App, tip: StoredTip) -> PublishedTrip:
    destinations = tuple(tip.destinations.split(","))
    airports = [app.index.get(code) for code in destinations if code in app.index]
    regions = {airport.continent for airport in airports}
    countries = {airport.country for airport in airports}
    continents = {CONTINENT_NAMES[region] for region in regions}
    return PublishedTrip(
        origins=_origins_named(app, tip.matched),
        destinations=destinations,
        regions=frozenset(regions | {ANYWHERE}),
        areas=frozenset(map(area_label, countries | continents)),
        trip=trip_type(tip.title),
    )


def _origins_named(app: App, keyword: str) -> tuple[str, ...]:
    """The tracked origins the keyword names by code or city, or all of them for a wider area."""
    origins = enabled_airports(app.db, app.index, "origin")
    wanted = keyword.lower()
    named_origins = [
        code for code in origins if wanted in (code.lower(), app.index.get(code).city.lower())
    ]
    return tuple(named_origins or origins)


def _last_covering_sweep(
    published: PublishedTrip, newest_first: list[Sweep], t_posted: int
) -> Sweep | None:
    before_the_post = (sweep for sweep in newest_first if sweep.at <= t_posted)
    return next((sweep for sweep in before_the_post if _covers(sweep, published)), None)


def _covers(sweep: Sweep, published: PublishedTrip) -> bool:
    """True when the sweep priced one of the deal's destinations from one of its origins."""
    shape = probed_shape(sweep.label)
    if not set(shape.origins) & set(published.origins):
        return False
    places = published.regions | published.areas | set(published.destinations)
    return bool(places & set(shape.targets))


def _expected_cover(app: App, published: PublishedTrip) -> str:
    """The sentinel slot that would sweep the place, or the Explore arm of an unswept origin."""
    listed = app.settings.get("sentinel.origins").split(",")
    sentinel_origins = {code.strip() for code in listed}
    region = min(published.regions - {ANYWHERE}, default=ANYWHERE)
    swept = [origin for origin in published.origins if origin in sentinel_origins]
    if swept:
        return f"{SENTINEL} {swept[0]}>{region} {ECONOMY}"
    return f"google-explore {published.origins[0]}>{region}"


def _most_underpriced_seen(
    app: App, published: PublishedTrip, t_first: int, t_last: int
) -> Sighting | None:
    """The price seen in the period that lies furthest below the usual price of its route."""
    seen = _cheapest_seen(app.db, published, t_first, t_last)
    of_the_trip_type = [fare for fare in seen if published.trip in ("", fare.kind)]
    expectations = app.scorer.expectations({fare.route for fare in of_the_trip_type})
    sightings = [
        Sighting(fare.price, expectations[fare.route].score(fare.price).z)
        for fare in of_the_trip_type
    ]
    return min(sightings, key=attrgetter("z"), default=None)


def _cheapest_seen(
    db: Database, published: PublishedTrip, t_first: int, t_last: int
) -> list[SeenFare]:
    origins, destinations = published.origins, published.destinations
    sql = CHEAPEST_SEEN.format(
        origins=placeholders(origins), destinations=placeholders(destinations)
    )
    return db.select(SeenFare, sql, (*origins, *destinations, t_first, t_last))
