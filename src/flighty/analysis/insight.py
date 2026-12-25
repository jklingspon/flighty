"""Google's typical price range per route and the 60-day price history of searched trips."""

import json
import math
from collections.abc import Collection
from itertools import chain

from flighty.clock import now
from flighty.db import Database, upsert_into, value_rows
from flighty.providers import PriceInsight, Quote

NEW_SAMPLE_WEIGHT = 0.3
PRICE_MATCH_TOLERANCE = 1.0
Route = tuple[str, str, str]
PriceRange = tuple[float, float]
DatePair = tuple[str, str]
PriceHistory = list[tuple[int, float]]
BLEND_TYPICAL_RANGE = (
    "INSERT INTO route_insight(origin, destination, kind, typical_low, typical_high, "
    "samples, updated_at) "
    "VALUES (:origin, :destination, :kind, :typical_low, :typical_high, 1, :updated_at) "
    "ON CONFLICT(origin, destination, kind) DO UPDATE SET typical_low = excluded.typical_low, "
    "typical_high = excluded.typical_high, samples = samples + 1, "
    "updated_at = excluded.updated_at"
)
FARE_KEY = ("origin", "destination", "depart_date", "return_date")
STORE_HISTORY = upsert_into("fare_history", (*FARE_KEY, "fetched_at", "points"), key=FARE_KEY)


def store_insight(db: Database, quote: Quote, insight: PriceInsight) -> bool:
    """Kept only when the insight prices the quote itself, which ties it to that route."""
    if abs(insight.current_price - quote.price) > PRICE_MATCH_TOLERANCE:
        return False
    _blend_typical_range(db, quote, insight)
    _store_history(db, quote, insight)
    return True


def typical_range(db: Database, origin: str, destination: str, kind: str) -> PriceRange | None:
    route = (origin, destination, kind)
    return typical_ranges(db, [route]).get(route)


def typical_ranges(db: Database, routes: Collection[Route]) -> dict[Route, PriceRange]:
    """Google's typical range of each route that has one, read in one query."""
    if not routes:
        return {}
    rows = db.query(
        "SELECT origin, destination, kind, typical_low, typical_high FROM route_insight "
        f"WHERE (origin, destination, kind) IN (VALUES {value_rows(routes)})",
        tuple(chain.from_iterable(routes)),
    )
    return {
        (row["origin"], row["destination"], row["kind"]): (row["typical_low"], row["typical_high"])
        for row in rows
    }


def trip_histories(db: Database, origin: str, destination: str) -> dict[DatePair, PriceHistory]:
    """Google's daily prices of the route's searched trips, by departure and return date."""
    rows = db.query(
        "SELECT depart_date, return_date, points FROM fare_history "
        "WHERE origin = ? AND destination = ?",
        (origin, destination),
    )
    return {(row["depart_date"], row["return_date"]): _points(row["points"]) for row in rows}


def _points(stored: str) -> PriceHistory:
    return [(at, price) for at, price in json.loads(stored)]


def _blend_typical_range(db: Database, quote: Quote, insight: PriceInsight) -> None:
    known = typical_range(db, *quote.route)
    low = _blend(known[0], insight.typical_low) if known else insight.typical_low
    high = _blend(known[1], insight.typical_high) if known else insight.typical_high
    blended = {
        "origin": quote.origin,
        "destination": quote.destination,
        "kind": quote.kind,
        "typical_low": low,
        "typical_high": high,
        "updated_at": now(),
    }
    db.execute(BLEND_TYPICAL_RANGE, blended)


def _blend(known: float, fresh: float) -> float:
    mixed = (1 - NEW_SAMPLE_WEIGHT) * math.log(known) + NEW_SAMPLE_WEIGHT * math.log(fresh)
    return math.exp(mixed)


def _store_history(db: Database, quote: Quote, insight: PriceInsight) -> None:
    history = {
        "origin": quote.origin,
        "destination": quote.destination,
        "depart_date": quote.depart_date,
        "return_date": quote.return_date,
        "fetched_at": now(),
        "points": json.dumps(insight.history),
    }
    db.execute(STORE_HISTORY, history)
