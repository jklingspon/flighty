"""A sparse, fast sweep of the world through Explore that flags sudden price collapses.

Explore prices serve as an index here. A collapse is confirmed by a live search before it counts.
"""

import random
import statistics
from dataclasses import dataclass

from flighty.app import App
from flighty.clock import SECONDS_PER_HOUR, days_from_today, now
from flighty.config import Settings
from flighty.db import Database, insert_into, named, placeholders
from flighty.providers import ECONOMY, Quote, cheapest
from flighty.scan.jobs import FinishedSearch
from flighty.trip import ONE_WAY, ROUND_TRIP

REGIONS = ("NA", "SA", "EU", "AS", "AF", "OC")
CABINS = (ECONOMY, "business")
MIN_HISTORY = 4
HISTORY_USED = 30
COLLAPSE_RATIO = 0.5
LONG_HAUL_KM = 4000
FLOOR_USD_PER_KM = {ECONOMY: 0.012, "business": 0.045}
REPEAT_AFTER_S = 12 * SECONDS_PER_HOUR
SENTINEL_TAG = "sentinel:"
STORE_PRICE = insert_into(
    "sentinel_price", ("origin", "destination", "cabin", "seen_at", "depart_date", "price")
)
STORE_HIT = insert_into(
    "sentinel_hit",
    ("at", "origin", "destination", "cabin", "depart_date", "price", "usual", "reason"),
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
    "SELECT origin, destination, cabin, price, ROW_NUMBER() OVER "
    "(PARTITION BY origin, destination, cabin ORDER BY seen_at DESC) AS recency "
    "FROM sentinel_price"
)
DROP_PRICES_OUT_OF_USE = (
    "DELETE FROM sentinel_price WHERE rowid IN (SELECT rowid FROM (SELECT rowid, ROW_NUMBER() OVER "
    "(PARTITION BY origin, destination, cabin ORDER BY seen_at DESC) AS recency "
    "FROM sentinel_price) WHERE recency > ?)"
)
SweptRoute = tuple[str, str, str]


@dataclass(frozen=True)
class Slot:
    origin: str
    region: str
    cabin: str

    @property
    def key(self) -> str:
        return f"{self.origin}|{self.region}|{self.cabin}"


@dataclass(frozen=True)
class Collapse:
    quote: Quote
    usual: float
    reason: str


def slots(settings: Settings) -> list[Slot]:
    origins = [code.strip() for code in settings.get("sentinel.origins").split(",") if code.strip()]
    return [
        Slot(origin, region, cabin) for origin in origins for region in REGIONS for cabin in CABINS
    ]


def stalest_slot(db: Database, candidates: list[Slot]) -> Slot | None:
    last_runs = _last_runs(db)

    def last_run(slot: Slot) -> int:
        return last_runs.get(slot.key, 0)

    return min(candidates, key=last_run, default=None)


def mark_run(db: Database, slot: Slot) -> None:
    db.execute(
        "INSERT INTO sentinel_run(slot, last_run) VALUES (?, ?) "
        "ON CONFLICT(slot) DO UPDATE SET last_run = excluded.last_run",
        (slot.key, now()),
    )


def random_departure(settings: Settings) -> str:
    lead_days = random.randint(
        settings.get("trip.min_lead_days"), settings.get("trip.horizon_days")
    )
    return days_from_today(lead_days).isoformat()


def judge_sweep(app: App, quotes: list[Quote]) -> list[Collapse]:
    """Stores the sweep's prices and returns the ones that collapsed against their own history."""
    history = _recent_prices(app.db, quotes)
    judged = [_collapse(app, quote, history.get(_swept_route(quote), [])) for quote in quotes]
    collapses = [collapse for collapse in judged if collapse]
    _store_prices(app.db, quotes)
    return [collapse for collapse in collapses if not _raised_recently(app.db, collapse.quote)]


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


def oldest_run_age_s(db: Database, candidates: list[Slot]) -> int | None:
    last_runs = _last_runs(db)
    if any(slot.key not in last_runs for slot in candidates) or not candidates:
        return None
    return now() - min(last_runs[slot.key] for slot in candidates)


def forget_prices_out_of_use(db: Database) -> None:
    """Keeps, per route and cabin, the newest prices that a collapse is judged against."""
    db.execute(DROP_PRICES_OUT_OF_USE, (HISTORY_USED,))


def _last_runs(db: Database) -> dict[str, int]:
    rows = db.query("SELECT slot, last_run FROM sentinel_run")
    return {row["slot"]: row["last_run"] for row in rows}


def _swept_route(quote: Quote) -> SweptRoute:
    return (quote.origin, quote.destination, quote.cabin)


def _store_prices(db: Database, quotes: list[Quote]) -> None:
    seen_at = now()
    db.executemany(STORE_PRICE, [named(quote) | {"seen_at": seen_at} for quote in quotes])


def _collapse(app: App, quote: Quote, history: list[float]) -> Collapse | None:
    usual = statistics.median(history) if history else 0.0
    if len(history) >= MIN_HISTORY and quote.price <= usual * COLLAPSE_RATIO:
        return Collapse(quote, usual, "half its usual sweep price or less")
    floor = _price_floor(app, quote)
    if floor and quote.price < floor:
        return Collapse(quote, usual or floor, "below the per-distance floor")
    return None


def _recent_prices(db: Database, quotes: list[Quote]) -> dict[SweptRoute, list[float]]:
    """The newest stored prices of every route in the sweep, read in one query."""
    origins = sorted({quote.origin for quote in quotes})
    destinations = sorted({quote.destination for quote in quotes})
    cabins = sorted({quote.cabin for quote in quotes})
    rows = db.query(
        f"SELECT origin, destination, cabin, price FROM ({PRICES_BY_RECENCY} "
        f"WHERE origin IN ({placeholders(origins)}) "
        f"AND destination IN ({placeholders(destinations)}) "
        f"AND cabin IN ({placeholders(cabins)})) WHERE recency <= ?",
        (*origins, *destinations, *cabins, HISTORY_USED),
    )
    prices: dict[SweptRoute, list[float]] = {}
    for row in rows:
        route = (row["origin"], row["destination"], row["cabin"])
        prices.setdefault(route, []).append(row["price"])
    return prices


def _price_floor(app: App, quote: Quote) -> float | None:
    km = app.index.distance_km(quote.origin, quote.destination)
    if km is None or km < LONG_HAUL_KM:
        return None
    return km * FLOOR_USD_PER_KM[quote.cabin]


def _raised_recently(db: Database, quote: Quote) -> bool:
    return bool(
        db.scalar(
            "SELECT 1 FROM sentinel_hit WHERE origin = ? AND destination = ? AND cabin = ? "
            "AND at > ?",
            (quote.origin, quote.destination, quote.cabin, now() - REPEAT_AFTER_S),
        )
    )
