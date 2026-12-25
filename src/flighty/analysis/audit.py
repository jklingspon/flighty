"""Compares stored fares of each source with a live search for the same dates."""

import sqlite3
from dataclasses import dataclass

from flighty.clock import SECONDS_PER_DAY, SECONDS_PER_HOUR, now, today
from flighty.db import Database, insert_into
from flighty.providers import LIVE_SOURCE
from flighty.trip import KIND_SQL, Trip

SAMPLES_PER_SLICE = 2
FRESH_WITHIN_S = SECONDS_PER_HOUR
WINDOW_S = 7 * SECONDS_PER_DAY
MIN_CHECKS = 8
PRICE_TOLERANCE = 0.05
RECORD_CHECK = insert_into(
    "source_audit",
    (
        "at",
        "source",
        "kind",
        "origin",
        "destination",
        "depart_date",
        "return_date",
        "stored_price",
        "live_price",
        "matched",
    ),
)


@dataclass(frozen=True)
class AuditedFare:
    """A stored price and the source that reported it, to be compared with a live search."""

    source: str
    price: float
    trip: Trip


@dataclass(frozen=True)
class MatchRate:
    source: str
    kind: str
    checks: int
    matched: int
    last_at: int
    rate: float
    trusted: bool


def fares_to_audit(db: Database) -> list[AuditedFare]:
    """A few fresh fares per source and trip type, the live source excluded."""
    slices = db.query(
        f"SELECT DISTINCT source, {KIND_SQL} AS kind FROM fare WHERE source != ? "
        "AND last_seen >= ?",
        (LIVE_SOURCE, now() - FRESH_WITHIN_S),
    )
    return [fare for found in slices for fare in _sample(db, found["source"], found["kind"])]


def record_check(db: Database, audited: AuditedFare, live_price: float) -> None:
    """A stored price counts as matched unless the live price is clearly higher."""
    trip = audited.trip
    check = {
        "at": now(),
        "source": audited.source,
        "kind": trip.kind,
        "origin": trip.origin,
        "destination": trip.destination,
        "depart_date": trip.depart_date,
        "return_date": trip.return_date,
        "stored_price": audited.price,
        "live_price": live_price,
        "matched": live_price <= audited.price * (1 + PRICE_TOLERANCE),
    }
    db.execute(RECORD_CHECK, check)


def match_rates(db: Database, min_rate: float) -> list[MatchRate]:
    rows = db.query(
        "SELECT source, kind, COUNT(*) AS checks, SUM(matched) AS matched, MAX(at) AS last_at "
        "FROM source_audit WHERE at >= ? GROUP BY source, kind ORDER BY source, kind",
        (now() - WINDOW_S,),
    )
    return [_with_verdict(row, min_rate) for row in rows]


def distrusted(db: Database, min_rate: float) -> set[tuple[str, str]]:
    rates = match_rates(db, min_rate)
    return {(rate.source, rate.kind) for rate in rates if not rate.trusted}


def _sample(db: Database, source: str, kind: str) -> list[AuditedFare]:
    rows = db.query(
        "SELECT origin, destination, depart_date, return_date, price, source FROM fare "
        f"WHERE source = :source AND {KIND_SQL} = :kind AND last_seen >= :fresh_since "
        "AND depart_date > :today ORDER BY random() LIMIT :samples",
        {
            "source": source,
            "kind": kind,
            "fresh_since": now() - FRESH_WITHIN_S,
            "today": today().isoformat(),
            "samples": SAMPLES_PER_SLICE,
        },
    )
    return [_audited(row) for row in rows]


def _audited(fare: sqlite3.Row) -> AuditedFare:
    trip = Trip(fare["origin"], fare["destination"], fare["depart_date"], fare["return_date"])
    return AuditedFare(fare["source"], fare["price"], trip)


def _with_verdict(counts: sqlite3.Row, min_rate: float) -> MatchRate:
    rate = counts["matched"] / counts["checks"]
    return MatchRate(
        source=counts["source"],
        kind=counts["kind"],
        checks=counts["checks"],
        matched=counts["matched"],
        last_at=counts["last_at"],
        rate=rate,
        trusted=counts["checks"] < MIN_CHECKS or rate >= min_rate,
    )
