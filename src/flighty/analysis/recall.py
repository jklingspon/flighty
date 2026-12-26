"""Compares published deals with flighty's own detections to measure what it misses."""

import re
from collections import Counter
from dataclasses import dataclass

from flighty.clock import SECONDS_PER_DAY, now
from flighty.db import Database
from flighty.db.rows import RecallCause, StoredTip
from flighty.trip import ONE_WAY, ROUND_TRIP

WINDOW_DAYS = 30
EARLIER_S = 3 * SECONDS_PER_DAY
LATER_S = 2 * SECONDS_PER_DAY
FOUND_FIRST = "found first"
FOUND_AFTER = "found after the post"
MISSED = "missed"
PRICE_SLACK = 1.25
TRIP_WORDING = {
    ROUND_TRIP: re.compile(r"(?i:round.?trip)|\bRT\b"),
    ONE_WAY: re.compile(r"(?i:one.?way)|\bOW\b"),
}
DETECTIONS_SINCE = (
    "SELECT destination, kind, price, created_at AS at FROM deal "
    "WHERE created_at >= :since AND verified_at IS NOT NULL "
    f"UNION ALL SELECT destination, '{ONE_WAY}', confirmed_one_way, at FROM sentinel_hit "
    "WHERE at >= :since AND confirmed_one_way IS NOT NULL "
    f"UNION ALL SELECT destination, '{ROUND_TRIP}', confirmed_round_trip, at FROM sentinel_hit "
    "WHERE at >= :since AND confirmed_round_trip IS NOT NULL"
)
CAUSES_SINCE = (
    f"SELECT {RecallCause.columns()} FROM recall_cause "
    "WHERE tip_id IN (SELECT id FROM tip WHERE first_seen > ?)"
)


@dataclass(frozen=True)
class Detection:
    """A fare that flighty found and a live search confirmed."""

    destination: str
    kind: str
    price: float
    at: int

    def answers(self, tip: StoredTip) -> bool:
        is_in_time = tip.published_at - EARLIER_S <= self.at <= tip.published_at + LATER_S
        is_same_place = self.destination in tip.destinations.split(",")
        is_same_kind = self.kind == (trip_type(tip.title) or self.kind)
        is_as_cheap = tip.price is None or self.price <= tip.price * PRICE_SLACK
        return is_in_time and is_same_place and is_same_kind and is_as_cheap


@dataclass(frozen=True)
class Judgement:
    """A published deal with the moment flighty first detected its destination, if it did."""

    tip: StoredTip
    detected_at: int | None

    @property
    def delay_s(self) -> int | None:
        return None if self.detected_at is None else self.detected_at - self.tip.published_at

    @property
    def outcome(self) -> str:
        if self.delay_s is None:
            return MISSED
        return FOUND_FIRST if self.delay_s <= 0 else FOUND_AFTER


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
    cause: RecallCause | None


def judgements(db: Database, days: int = WINDOW_DAYS) -> list[Judgement]:
    """Every published deal from a tracked origin to a wanted place, newest first."""
    tips = db.select(
        StoredTip,
        f"SELECT {StoredTip.columns()} FROM tip WHERE destinations != '' AND matched != '' "
        "AND first_seen > ? ORDER BY first_seen DESC",
        (_window_start(days),),
    )
    detections = _detections_around(db, tips)
    return [Judgement(tip, _first_detection(tip, detections)) for tip in tips]


def trip_type(title: str) -> str:
    """The trip type a title names, or nothing when it names none or both."""
    named_kinds = [kind for kind, wording in TRIP_WORDING.items() if wording.search(title)]
    return named_kinds[0] if len(named_kinds) == 1 else ""


def recall_rows(db: Database, days: int = WINDOW_DAYS) -> list[RecallRow]:
    """One row per published deal, with the outcome and the stored cause of a late or missed one."""
    stored = db.select(RecallCause, CAUSES_SINCE, (_window_start(days),))
    causes = {cause.tip_id: cause for cause in stored}
    return [_row(judgement, causes.get(judgement.tip.id)) for judgement in judgements(db, days)]


def summary(rows: list[RecallRow]) -> dict[str, int]:
    counts = dict.fromkeys((FOUND_FIRST, FOUND_AFTER, MISSED), 0)
    for row in rows:
        counts[row.outcome] += 1
    return counts


def cause_counts(rows: list[RecallRow]) -> dict[str, int]:
    """How many late or missed deals each cause explains, the most common cause first."""
    counted = Counter(row.cause.cause for row in rows if row.cause and row.outcome != FOUND_FIRST)
    return dict(counted.most_common())


def _window_start(days: int) -> int:
    return now() - days * SECONDS_PER_DAY


def _detections_around(db: Database, tips: list[StoredTip]) -> list[Detection]:
    """Every deal and collapse recent enough to answer one of the tips, read in one query."""
    if not tips:
        return []
    earliest = min(tip.published_at for tip in tips) - EARLIER_S
    return db.select(Detection, DETECTIONS_SINCE, {"since": earliest})


def _row(judgement: Judgement, cause: RecallCause | None) -> RecallRow:
    tip = judgement.tip
    return RecallRow(
        title=tip.title,
        link=tip.link,
        source=tip.source,
        posted_at=tip.published_at,
        mistake=tip.mistake,
        detected_at=judgement.detected_at,
        outcome=judgement.outcome,
        delay_s=judgement.delay_s,
        cause=cause,
    )


def _first_detection(tip: StoredTip, detections: list[Detection]) -> int | None:
    return min((found.at for found in detections if found.answers(tip)), default=None)
