"""Deal creation, verification outcomes and expiry."""

import math
from dataclasses import dataclass

from flighty.analysis.baseline import Expectation, Score
from flighty.bags import price_with_bag
from flighty.clock import SECONDS_PER_HOUR, now, today
from flighty.config import Settings
from flighty.db import ColumnValue, Database, insert_into, set_by_name
from flighty.db.rows import Deal
from flighty.providers import LIVE_SOURCE, Quote

FIRST_VERIFY_INTERVAL_S = 30 * 60
MISTAKE_VERIFY_INTERVAL_S = 15 * 60
MAX_VERIFY_INTERVAL_S = 12 * SECONDS_PER_HOUR
RETRY_AFTER_MISS_S = 10 * 60
MISSES_BEFORE_EXPIRY = 2
BETTER_PRICE_RATIO = 0.97
DEARER_PRICE_RATIO = 1.03
VERIFY_Z_SLACK = 0.4
PRICE_ROSE = "price rose"
NO_LONGER_OFFERED = "no longer offered"
DEPARTED = "departure date passed"
SELECT_DEAL = f"SELECT {Deal.columns()} FROM deal"
FLIGHT_COLUMNS = (
    "carrier",
    "stops",
    "duration_min",
    "via",
    "t_depart",
    "flight_numbers",
    "link",
    "source",
)
JUDGED_COLUMNS = ("price", "expected", "z", "tier")
OPENED_COLUMNS = (
    "origin",
    "destination",
    "kind",
    "depart_date",
    "return_date",
    "cabin",
    *JUDGED_COLUMNS,
    *FLIGHT_COLUMNS,
    "opened_tier",
    "opened_source",
    "state",
    "created_at",
    "verified_at",
    "next_verify_at",
    "verify_interval_s",
)
OPEN_DEAL = insert_into("deal", OPENED_COLUMNS)
IMPROVE_DEAL = (
    f"UPDATE deal SET {set_by_name(('depart_date', 'return_date'))}, "
    f"{set_by_name(JUDGED_COLUMNS)}, {set_by_name(FLIGHT_COLUMNS)}, misses = 0, "
    "state = CASE WHEN :is_live THEN 'live' ELSE state END, "
    "verified_at = CASE WHEN :is_live THEN :moment ELSE verified_at END, "
    "next_verify_at = :next_verify_at WHERE id = :id"
)
CONFIRM_DEAL = (
    f"UPDATE deal SET state = 'live', {set_by_name(JUDGED_COLUMNS)}, "
    f"{set_by_name(FLIGHT_COLUMNS)}, "
    "misses = 0, verified_at = :moment, verify_interval_s = :interval_s, "
    "next_verify_at = :moment + :interval_s WHERE id = :id"
)
EXPIRE_DEPARTED = (
    "UPDATE deal SET state = 'expired', expired_at = ?, expiry_reason = ?, expired_price = NULL "
    "WHERE state != 'expired' AND depart_date < ? RETURNING id"
)


@dataclass(frozen=True)
class DealChange:
    """A deal opened or improved, or a cheaper cached price that a live search has to confirm."""

    deal_id: int
    is_new: bool
    unconfirmed: Quote | None = None


class DealBook:
    def __init__(self, db: Database, settings: Settings) -> None:
        self._db = db
        self._settings = settings

    def consider(self, quote: Quote, score: Score) -> DealChange | None:
        if quote.price < self._settings.get("deal.min_price"):
            return None
        active = self._active(*quote.route)
        if active is not None:
            self._recheck_when_dearer(active, quote)
            return self._consider_improving(active, quote)
        if not self._qualifies(price_with_bag(quote), score):
            return None
        return DealChange(self._open(quote, score), is_new=True)

    def apply_verification(self, deal_id: int, found: Quote | None) -> str:
        deal = load_deal(self._db, deal_id)
        if deal is None or deal.state == "expired":
            return "expired"
        if found is None:
            return self._record_miss(deal)
        score = _baseline_of(deal).score(price_with_bag(found))
        slack_threshold = self._settings.get("deal.z_threshold") + VERIFY_Z_SLACK
        if score.z > slack_threshold:
            return self.expire(deal_id, PRICE_ROSE, found.price)
        return self._confirm(deal, found, score)

    def expire(self, deal_id: int, reason: str, price_found: float | None = None) -> str:
        self._db.execute(
            "UPDATE deal SET state = 'expired', expired_at = ?, expiry_reason = ?, "
            "expired_price = ? WHERE id = ? AND state != 'expired'",
            (now(), reason, price_found, deal_id),
        )
        return "expired"

    def expire_departed(self) -> list[int]:
        """Expires every deal whose departure has passed and returns their ids."""
        expired = self._db.query(EXPIRE_DEPARTED, (now(), DEPARTED, today().isoformat()))
        return [row["id"] for row in expired]

    def due_for_verification(self, limit: int) -> list[Deal]:
        return self._db.select(
            Deal,
            f"{SELECT_DEAL} WHERE state != 'expired' AND next_verify_at <= ? "
            "ORDER BY tier = 'mistake' DESC, z ASC LIMIT ?",
            (now(), limit),
        )

    def tier(self, price: float, score: Score) -> str:
        is_extreme = score.z <= self._settings.get("deal.mistake_z")
        is_fraction = price <= score.expected * self._settings.get("deal.mistake_ratio")
        return "mistake" if is_extreme and is_fraction else "deal"

    def _recheck_when_dearer(self, active: Deal, quote: Quote) -> None:
        is_dearer = quote.price > active.price * DEARER_PRICE_RATIO
        if is_dearer and quote.source == LIVE_SOURCE and quote.trip == active.trip:
            self._db.execute("UPDATE deal SET next_verify_at = ? WHERE id = ?", (now(), active.id))

    def _consider_improving(self, active: Deal, quote: Quote) -> DealChange | None:
        if price_with_bag(quote) >= price_with_bag(active) * BETTER_PRICE_RATIO:
            return None
        if active.state == "live" and quote.source != LIVE_SOURCE:
            return DealChange(active.id, is_new=False, unconfirmed=quote)
        self._improve(active.id, quote, _baseline_of(active).score(price_with_bag(quote)))
        return DealChange(active.id, is_new=False)

    def _qualifies(self, price: float, score: Score) -> bool:
        if self.tier(price, score) == "mistake":
            return True
        has_history = score.history >= self._settings.get("deal.min_history")
        return has_history and score.z <= self._settings.get("deal.z_threshold")

    def _active(self, origin: str, destination: str, kind: str) -> Deal | None:
        return self._db.select_one(
            Deal,
            f"{SELECT_DEAL} WHERE origin = ? AND destination = ? AND kind = ? "
            "AND state != 'expired'",
            (origin, destination, kind),
        )

    def _open(self, quote: Quote, score: Score) -> int:
        judged = self._judged(quote, score)
        tier = judged["tier"]
        is_live = quote.source == LIVE_SOURCE
        interval = MISTAKE_VERIFY_INTERVAL_S if tier == "mistake" else FIRST_VERIFY_INTERVAL_S
        moment = now()
        opened = {
            "origin": quote.origin,
            "destination": quote.destination,
            "kind": quote.kind,
            "depart_date": quote.depart_date,
            "return_date": quote.return_date,
            "cabin": quote.cabin,
            "opened_tier": tier,
            "opened_source": quote.source,
            "state": "live" if is_live else "candidate",
            "created_at": moment,
            "verified_at": moment if is_live else None,
            "next_verify_at": moment + interval if is_live else moment,
            "verify_interval_s": interval,
        }
        return self._db.execute(OPEN_DEAL, opened | judged | _flight(quote)).lastrowid

    def _improve(self, deal_id: int, quote: Quote, score: Score) -> None:
        is_live = quote.source == LIVE_SOURCE
        moment = now()
        improved = {
            "id": deal_id,
            "depart_date": quote.depart_date,
            "return_date": quote.return_date,
            "is_live": is_live,
            "moment": moment,
            "next_verify_at": moment + FIRST_VERIFY_INTERVAL_S if is_live else moment,
        }
        self._db.execute(IMPROVE_DEAL, improved | self._judged(quote, score) | _flight(quote))

    def _confirm(self, deal: Deal, found: Quote, score: Score) -> str:
        was_candidate = deal.state == "candidate"
        interval = deal.verify_interval_s
        confirmed = {
            "id": deal.id,
            "moment": now(),
            "interval_s": interval if was_candidate else min(interval * 2, MAX_VERIFY_INTERVAL_S),
        }
        self._db.execute(CONFIRM_DEAL, confirmed | self._judged(found, score) | _flight(found))
        return "live"

    def _judged(self, quote: Quote, score: Score) -> dict[str, ColumnValue]:
        return {
            "price": quote.price,
            "expected": score.expected,
            "z": score.z,
            "tier": self.tier(price_with_bag(quote), score),
        }

    def _record_miss(self, deal: Deal) -> str:
        misses = deal.misses + 1
        if misses >= MISSES_BEFORE_EXPIRY:
            return self.expire(deal.id, NO_LONGER_OFFERED)
        self._db.execute(
            "UPDATE deal SET misses = ?, next_verify_at = ? WHERE id = ?",
            (misses, now() + RETRY_AFTER_MISS_S, deal.id),
        )
        return deal.state


def _flight(quote: Quote) -> dict[str, ColumnValue]:
    return {column: getattr(quote, column) for column in FLIGHT_COLUMNS}


def _baseline_of(deal: Deal) -> Expectation:
    """The typical price and spread at opening, which later sightings of the deal cannot move."""
    log_typical = math.log(deal.expected)
    spread = (math.log(price_with_bag(deal)) - log_typical) / deal.z
    return Expectation(log_typical, spread, history=0)


def load_deal(db: Database, deal_id: int) -> Deal | None:
    return db.select_one(Deal, f"{SELECT_DEAL} WHERE id = ?", (deal_id,))
