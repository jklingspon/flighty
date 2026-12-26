"""Sparse, fast sweeps that flag sudden price collapses.

Kiwi prices areas over the whole horizon. Explore prices regions and Skiplagged the main airports
of each destination group on one random date. A collapse is confirmed by a live search before it
counts.
"""

import random
import statistics
from collections.abc import Mapping
from dataclasses import dataclass
from operator import attrgetter

from flighty.analysis.traffic import main_airports_first
from flighty.app import App
from flighty.clock import SECONDS_PER_HOUR, SECONDS_PER_MINUTE, days_from_today, now
from flighty.config import Settings
from flighty.db import Database, insert_into, named, placeholders
from flighty.db.rows import SentinelHit
from flighty.geo.groups import load_groups
from flighty.providers import ECONOMY, HORIZON_SOURCE, Quote, cheapest
from flighty.scan.jobs import FinishedSearch, is_queued
from flighty.trip import KIND_SQL, ONE_WAY, ROUND_TRIP

REGIONS = ("NA", "SA", "EU", "AS", "AF", "OC")
CABINS = (ECONOMY, "business")
HISTORY_USED = 30
LONG_HAUL_KM = 4000
FLOOR_USD_PER_KM = {ECONOMY: 0.012, "business": 0.045}
REPEAT_AFTER_S = 12 * SECONDS_PER_HOUR
RETRY_REFUSED_AFTER_S = 5 * SECONDS_PER_MINUTE
REFUSALS_AT_THE_SHORTEST_REST = 10
MAX_DOUBLINGS = 4
UNWEIGHTED = 1.0
NEVER = 0
SENTINEL_TAG = "sentinel:"
SERIES_SQL = f"origin, destination, cabin, source, {KIND_SQL}"
STORE_PRICE = insert_into(
    "sentinel_price",
    ("origin", "destination", "cabin", "source", "seen_at", "depart_date", "return_date", "price"),
)
STORE_HIT = insert_into(
    "sentinel_hit",
    (
        "at",
        "origin",
        "destination",
        "cabin",
        "depart_date",
        "return_date",
        "price",
        "usual",
        "reason",
    ),
)
KEEP_LOWEST_CONFIRMED = {
    ONE_WAY: (
        "UPDATE sentinel_hit SET confirmed_one_way = "
        "MIN(COALESCE(confirmed_one_way, :price), :price) WHERE id = :id"
    ),
    ROUND_TRIP: (
        "UPDATE sentinel_hit SET confirmed_round_trip = "
        "MIN(COALESCE(confirmed_round_trip, :price), :price) WHERE id = :id"
    ),
}
PRICES_BY_RECENCY = (
    f"SELECT {SERIES_SQL} AS kind, price, ROW_NUMBER() OVER "
    f"(PARTITION BY {SERIES_SQL} ORDER BY seen_at DESC) AS recency FROM sentinel_price"
)
DROP_PRICES_OUT_OF_USE = (
    "DELETE FROM sentinel_price WHERE rowid IN (SELECT rowid FROM (SELECT rowid, ROW_NUMBER() OVER "
    f"(PARTITION BY {SERIES_SQL} ORDER BY seen_at DESC) AS recency "
    "FROM sentinel_price) WHERE recency > ?)"
)
MARK_RUN = (
    "INSERT INTO sentinel_run(slot, last_run, last_success, refusals) "
    "VALUES (:slot, :now, :swept_at, :refusals) "
    "ON CONFLICT(slot) DO UPDATE SET last_run = excluded.last_run, "
    "last_success = MAX(last_success, excluded.last_success), "
    "refusals = CASE WHEN excluded.refusals THEN refusals + 1 ELSE 0 END"
)
PriceSeries = tuple[str, str, str, str, str]


@dataclass(frozen=True)
class CollapseRule:
    """How far below the median of its own series a price has to fall.

    A price for one random date needs more history, because it also moves with the season.
    """

    ratio: float
    min_history: int
    reason: str

    def is_met_by(self, price: float, history: list[float]) -> bool:
        if len(history) < self.min_history:
            return False
        return price <= statistics.median(history) * self.ratio and price <= min(history)


ONE_DATE_RULE = CollapseRule(0.5, 8, "half its usual sweep price or less")
WHOLE_HORIZON_RULE = CollapseRule(0.7, 4, "30% or more below its usual cheapest date")
BELOW_FLOOR = "below the per-distance floor"
CLOSE_TO_ECONOMY = "long-haul business at 1.5 times the economy fare or less"
MOST_TIMES_ECONOMY = 1.5
MIN_ECONOMY_HISTORY = 8
BUSINESS_FALL_RATIO = 0.8
YARDSTICK_LABELS = {
    BELOW_FLOOR: "floor for this distance",
    CLOSE_TO_ECONOMY: "economy is usually about",
}


@dataclass(frozen=True)
class Slot:
    """One sweep target from one origin: a region, a country or an airport, in one cabin.

    The kind is set for a sweep that prices one-ways and round trips apart.
    """

    origin: str
    target: str
    cabin: str
    weight: float = UNWEIGHTED
    kind: str = ""

    @property
    def key(self) -> str:
        parts = (self.origin, self.target, self.cabin, self.kind)
        return "|".join(part for part in parts if part)


@dataclass(frozen=True)
class SlotRun:
    last_run: int
    last_success: int
    refusals: int

    @property
    def rested_at(self) -> int:
        """When to try again. The rest doubles once a slot goes on being refused."""
        if not self.refusals:
            return self.last_run
        doublings = min(max(self.refusals - REFUSALS_AT_THE_SHORTEST_REST, 0), MAX_DOUBLINGS)
        return self.last_run + RETRY_REFUSED_AFTER_S * 2**doublings


NEVER_RUN = SlotRun(NEVER, NEVER, 0)


@dataclass(frozen=True)
class Collapse:
    """A price far under its usual level, or under the floor for its distance."""

    quote: Quote
    usual: float
    reason: str

    @property
    def yardstick(self) -> str:
        label = YARDSTICK_LABELS.get(self.reason, "usually about")
        return f"{label} ${self.usual:.0f}"


def sweep_origins(settings: Settings) -> list[str]:
    return [code.strip() for code in settings.get("sentinel.origins").split(",") if code.strip()]


def is_long_haul(app: App, origin: str, destination: str) -> bool:
    km = app.index.distance_km(origin, destination)
    return km is not None and km >= LONG_HAUL_KM


def slots(settings: Settings, region_weights: Mapping[str, float] | None = None) -> list[Slot]:
    """Every slot of the sentinel origins, weighted by the interest in its region when given."""
    weights = region_weights or {}
    return [
        Slot(origin, region, cabin, weights.get(region, UNWEIGHTED))
        for origin in sweep_origins(settings)
        for region in REGIONS
        for cabin in CABINS
    ]


def gateway_slots(app: App) -> list[Slot]:
    """One slot per sentinel origin and main airport of each enabled destination group."""
    weights = _gateway_weights(app)
    return [
        Slot(origin, airport, ECONOMY, weight)
        for origin in sweep_origins(app.settings)
        for airport, weight in weights.items()
        if airport != origin
    ]


def interest_by_region(app: App) -> dict[str, float]:
    """The weight of the heaviest enabled destination group that has an airport in each region."""
    weights: dict[str, float] = {}
    for group in load_groups(app.db, app.index, role="destination"):
        regions = {app.index.get(code).continent for code in group.airports if group.enabled}
        for region in regions:
            weights[region] = max(weights.get(region, UNWEIGHTED), group.weight)
    return weights


def next_slot(db: Database, candidates: list[Slot]) -> Slot | None:
    """The slot whose last sweep is oldest for its weight, passing over those refused of late."""
    runs = _runs(db)
    moment = now()

    def urgency(slot: Slot) -> float:
        return slot.weight * (moment - runs.get(slot.key, NEVER_RUN).last_success)

    def is_rested(slot: Slot) -> bool:
        return runs.get(slot.key, NEVER_RUN).rested_at <= moment

    rested = [slot for slot in candidates if is_rested(slot)]
    return max(rested or candidates, key=urgency, default=None)


def mark_run(db: Database, slot: Slot, swept: bool) -> None:
    """Notes that the slot was tried now, and that it was swept when the request succeeded."""
    moment = now()
    swept_at, refusals = (moment, 0) if swept else (NEVER, 1)
    run = {"slot": slot.key, "now": moment, "swept_at": swept_at, "refusals": refusals}
    db.execute(MARK_RUN, run)


def random_departure(settings: Settings) -> str:
    lead_days = random.randint(
        settings.get("trip.min_lead_days"), settings.get("trip.horizon_days")
    )
    return days_from_today(lead_days).isoformat()


def judge_sweep(app: App, quotes: list[Quote]) -> list[Collapse]:
    """Stores the sweep's prices and returns the ones that collapsed against their own history."""
    history = _recent_prices(app.db, quotes)
    economy = _economy_prices(app, quotes)
    judged = [
        _collapse(app, quote, history.get(_series(quote), []))
        or _cheap_business(quote, economy.get(quote.route), history.get(_series(quote), []))
        for quote in one_per_route(quotes)
    ]
    collapses = [collapse for collapse in judged if collapse]
    _store_prices(app.db, one_per_route(quotes))
    return [collapse for collapse in collapses if not _raised_recently(app.db, collapse.quote)]


def one_per_route(quotes: list[Quote]) -> list[Quote]:
    """The cheapest quote of each route. A sweep can list a city twice, or an airport by date."""
    by_route: dict[tuple[str, str, str], Quote] = {}
    for quote in sorted(quotes, key=attrgetter("price")):
        by_route.setdefault(quote.route, quote)
    return list(by_route.values())


def store_hit(db: Database, collapse: Collapse) -> int:
    hit = named(collapse.quote) | {"at": now(), "usual": collapse.usual, "reason": collapse.reason}
    return db.execute(STORE_HIT, hit).lastrowid


def record(db: Database, search: FinishedSearch) -> None:
    """Writes the live price found for a collapse beside it."""
    best = cheapest(search.quotes)
    if not search.tag.startswith(SENTINEL_TAG) or best is None:
        return
    confirmed = {"price": best.price, "id": int(search.tag.removeprefix(SENTINEL_TAG))}
    db.execute(KEEP_LOWEST_CONFIRMED[best.kind], confirmed)


def close_check(db: Database, tag: str) -> SentinelHit | None:
    """The collapse whose last live search has just ended, or None while others are queued."""
    if not tag.startswith(SENTINEL_TAG) or is_queued(db, tag):
        return None
    hit_id = int(tag.removeprefix(SENTINEL_TAG))
    db.execute("UPDATE sentinel_hit SET checked_at = ? WHERE id = ?", (now(), hit_id))
    return db.select_one(
        SentinelHit, f"SELECT {SentinelHit.columns()} FROM sentinel_hit WHERE id = ?", (hit_id,)
    )


def oldest_sweep_age_s(db: Database, candidates: list[Slot]) -> int | None:
    """Seconds since the stalest slot was last swept, once every slot has been."""
    runs = _runs(db)
    sweeps = [runs.get(slot.key, NEVER_RUN).last_success for slot in candidates]
    if NEVER in sweeps or not sweeps:
        return None
    return now() - min(sweeps)


def forget_prices_out_of_use(db: Database) -> None:
    """Keeps, per route and cabin, the newest prices that a collapse is judged against."""
    db.execute(DROP_PRICES_OUT_OF_USE, (HISTORY_USED,))


def _gateway_weights(app: App) -> dict[str, float]:
    """The busiest airports of every enabled group, each with the weight of its heaviest group."""
    groups = [group for group in load_groups(app.db, app.index, "destination") if group.enabled]
    wanted = {code for group in groups for code in group.airports}
    ranked = main_airports_first(app.db, app.index, wanted)
    per_group = app.settings.get("sentinel.gateways")
    weights: dict[str, float] = {}
    for group in groups:
        gateways = [code for code in ranked if code in group.airports][:per_group]
        for code in gateways:
            weights[code] = max(weights.get(code, 0.0), group.weight)
    return weights


def _runs(db: Database) -> dict[str, SlotRun]:
    rows = db.query("SELECT slot, last_run, last_success, refusals FROM sentinel_run")
    return {slot: SlotRun(*run) for slot, *run in rows}


def _series(quote: Quote) -> PriceSeries:
    """Prices are compared only with earlier ones of the same source and trip type."""
    return (quote.origin, quote.destination, quote.cabin, quote.source, quote.kind)


def _store_prices(db: Database, quotes: list[Quote]) -> None:
    seen_at = now()
    db.executemany(STORE_PRICE, [named(quote) | {"seen_at": seen_at} for quote in quotes])


def _collapse(app: App, quote: Quote, history: list[float]) -> Collapse | None:
    rule = WHOLE_HORIZON_RULE if quote.source == HORIZON_SOURCE else ONE_DATE_RULE
    if rule.is_met_by(quote.price, history):
        return Collapse(quote, statistics.median(history), rule.reason)
    floor = _price_floor(app, quote)
    if floor and quote.price < floor:
        return Collapse(quote, floor, BELOW_FLOOR)
    return None


def _cheap_business(quote: Quote, economy: float | None, history: list[float]) -> Collapse | None:
    """Some routes always sell business near the economy fare, which their own history shows."""
    if economy is None or quote.price > economy * MOST_TIMES_ECONOMY:
        return None
    is_usual = history and quote.price > statistics.median(history) * BUSINESS_FALL_RATIO
    return None if is_usual else Collapse(quote, economy, CLOSE_TO_ECONOMY)


def _economy_prices(app: App, quotes: list[Quote]) -> dict[tuple[str, str, str], float]:
    """The typical economy fare of each long-haul route swept in business."""
    premium = [
        quote
        for quote in one_per_route(quotes)
        if quote.cabin != ECONOMY and is_long_haul(app, quote.origin, quote.destination)
    ]
    scores = app.scorer.score_quotes(premium)
    return {
        quote.route: score.expected
        for quote, score in zip(premium, scores, strict=True)
        if score.history >= MIN_ECONOMY_HISTORY
    }


def _recent_prices(db: Database, quotes: list[Quote]) -> dict[PriceSeries, list[float]]:
    """The newest stored prices of every series in the sweep, read in one query."""
    origins = sorted({quote.origin for quote in quotes})
    destinations = sorted({quote.destination for quote in quotes})
    cabins = sorted({quote.cabin for quote in quotes})
    rows = db.query(
        f"SELECT origin, destination, cabin, source, kind, price FROM ({PRICES_BY_RECENCY} "
        f"WHERE origin IN ({placeholders(origins)}) "
        f"AND destination IN ({placeholders(destinations)}) "
        f"AND cabin IN ({placeholders(cabins)})) WHERE recency <= ?",
        (*origins, *destinations, *cabins, HISTORY_USED),
    )
    prices: dict[PriceSeries, list[float]] = {}
    for *series, price in rows:
        prices.setdefault(tuple(series), []).append(price)
    return prices


def _price_floor(app: App, quote: Quote) -> float | None:
    if not is_long_haul(app, quote.origin, quote.destination):
        return None
    km = app.index.distance_km(quote.origin, quote.destination)
    directions = 2 if quote.return_date else 1
    return directions * km * FLOOR_USD_PER_KM[quote.cabin]


def _raised_recently(db: Database, quote: Quote) -> bool:
    return bool(
        db.scalar(
            "SELECT 1 FROM sentinel_hit WHERE origin = ? AND destination = ? AND cabin = ? "
            "AND at > ?",
            (quote.origin, quote.destination, quote.cabin, now() - REPEAT_AFTER_S),
        )
    )
