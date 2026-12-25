"""Compares published deals with flighty's own detections to measure what it misses."""

from dataclasses import dataclass

from flighty.clock import SECONDS_PER_DAY, now
from flighty.db import Database
from flighty.db.rows import StoredTip

WINDOW_DAYS = 30
EARLIER_S = 3 * SECONDS_PER_DAY
LATER_S = 2 * SECONDS_PER_DAY
FOUND_FIRST = "found first"
FOUND_AFTER = "found after the post"
MISSED = "missed"
DETECTIONS_SINCE = (
    "SELECT destination, created_at AS at FROM deal WHERE created_at >= :since "
    "UNION ALL SELECT destination, at FROM sentinel_hit WHERE at >= :since"
)


@dataclass(frozen=True)
class Detection:
    destination: str
    at: int


@dataclass(frozen=True)
class RecallRow:
    title: str
    link: str
    source: str
    posted_at: int
    mistake: int
    detected_at: int | None
    outcome: str
    delay_s: int | None


def recall_rows(db: Database) -> list[RecallRow]:
    """One row per published deal from a tracked origin to a wanted place, with the outcome."""
    tips = db.select(
        StoredTip,
        f"SELECT {StoredTip.columns()} FROM tip WHERE destinations != '' AND matched != '' "
        "AND first_seen > ? ORDER BY first_seen DESC",
        (now() - WINDOW_DAYS * SECONDS_PER_DAY,),
    )
    detections = _detections_around(db, tips)
    return [_judged(tip, detections) for tip in tips]


def summary(rows: list[RecallRow]) -> dict[str, int]:
    counts = dict.fromkeys((FOUND_FIRST, FOUND_AFTER, MISSED), 0)
    for row in rows:
        counts[row.outcome] += 1
    return counts


def _detections_around(db: Database, tips: list[StoredTip]) -> list[Detection]:
    """Every deal and collapse recent enough to answer one of the tips, read in one query."""
    if not tips:
        return []
    earliest = min(tip.published_at for tip in tips) - EARLIER_S
    return db.select(Detection, DETECTIONS_SINCE, {"since": earliest})


def _judged(tip: StoredTip, detections: list[Detection]) -> RecallRow:
    detected_at = _first_detection(tip, detections)
    delay_s = None if detected_at is None else detected_at - tip.published_at
    return RecallRow(
        title=tip.title,
        link=tip.link,
        source=tip.source,
        posted_at=tip.published_at,
        mistake=tip.mistake,
        detected_at=detected_at,
        outcome=_outcome(delay_s),
        delay_s=delay_s,
    )


def _outcome(delay_s: int | None) -> str:
    if delay_s is None:
        return MISSED
    return FOUND_FIRST if delay_s <= 0 else FOUND_AFTER


def _first_detection(tip: StoredTip, detections: list[Detection]) -> int | None:
    destinations = tip.destinations.split(",")
    earliest, latest = tip.published_at - EARLIER_S, tip.published_at + LATER_S
    moments = [
        detection.at
        for detection in detections
        if detection.destination in destinations and earliest <= detection.at <= latest
    ]
    return min(moments, default=None)
