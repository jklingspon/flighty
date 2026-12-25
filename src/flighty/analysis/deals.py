"""Deal creation, verification outcomes and expiry."""

import math
from dataclasses import dataclass

from flighty.analysis.baseline import Expectation, Score
from flighty.clock import SECONDS_PER_HOUR, now, today
from flighty.config import Settings
from flighty.db import Database, insert_into
from flighty.db.rows import Deal
from flighty.providers import LIVE_SOURCE, Quote

FIRST_VERIFY_INTERVAL_S = 30 * 60
MISTAKE_VERIFY_INTERVAL_S = 15 * 60
MAX_VERIFY_INTERVAL_S = 12 * SECONDS_PER_HOUR
RETRY_AFTER_MISS_S = 10 * 60
MISSES_BEFORE_EXPIRY = 2
BETTER_PRICE_RATIO = 0.97
VERIFY_Z_SLACK = 0.4
PRICE_ROSE = "price rose"
NO_LONGER_OFFERED = "no longer offered"
DEPARTED = "departure date passed"
SELECT_DEAL = f"SELECT {Deal.columns()} FROM deal"
OPENED_COLUMNS = (
    "origin",
    "destination",
    "kind",
    "depart_date",
    "return_date",
    "price",
    "expected",
    "z",
    "tier",
    "state",
    "carrier",
    "stops",
    "via",
    "cabin",
    "source",
    "created_at",
    "verified_at",
    "next_verify_at",
    "verify_interval_s",
)
OPEN_DEAL = insert_into("deal", OPENED_COLUMNS)
IMPROVE_DEAL = (
    "UPDATE deal SET depart_date = :depart_date, return_date = :return_date, price = :price, "
    "expected = :expected, z = :z, tier = :tier, carrier = :carrier, stops = :stops, "
    "via = :via, source = :source, misses = 0, "
    "state = CASE WHEN :is_live THEN 'live' ELSE state END, "
    "verified_at = CASE WHEN :is_live THEN :moment ELSE verified_at END, "
    "next_verify_at = :next_verify_at WHERE id = :id"
)
CONFIRM_DEAL = (
    "UPDATE deal SET state = 'live', price = :price, expected = :expected, z = :z, "
    "tier = :tier, misses = 0, verified_at = :moment, verify_interval_s = :interval_s, "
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
            return self._consider_improving(active, quote)
        if not self._qualifies(quote.price, score):
            return None
        return DealChange(self._open(quote, score), is_new=True)

    def apply_verification(self, deal_id: int, price: float | None) -> str:
        deal = load_deal(self._db, deal_id)
        if deal is None or deal.state == "expired":
            return "expired"
        if price is None:
            return self._record_miss(deal)
        score = _baseline_of(deal).score(price)
        slack_threshold = self._settings.get("deal.z_threshold") + VERIFY_Z_SLACK
        if score.z > slack_threshold:
            return self.expire(deal_id, PRICE_ROSE, price)
        return self._confirm(deal, price, score)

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

    def _consider_improving(self, active: Deal, quote: Quote) -> DealChange | None:
        if quote.price >= active.price * BETTER_PRICE_RATIO:
            return None
        if active.state == "live" and quote.source != LIVE_SOURCE:
            return DealChange(active.id, is_new=False, unconfirmed=quote)
        self._improve(active.id, quote, _baseline_of(active).score(quote.price))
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
        tier = self.tier(quote.price, score)
        is_live = quote.source == LIVE_SOURCE
        interval = MISTAKE_VERIFY_INTERVAL_S if tier == "mistake" else FIRST_VERIFY_INTERVAL_S
        moment = now()
        opened = {
            "origin": quote.origin,
            "destination": quote.destination,
            "kind": quote.kind,
            "depart_date": quote.depart_date,
            "return_date": quote.return_date,
            "price": quote.price,
            "expected": score.expected,
            "z": score.z,
            "tier": tier,
            "state": "live" if is_live else "candidate",
            "carrier": quote.carrier,
            "stops": quote.stops,
            "via": quote.via,
            "cabin": quote.cabin,
            "source": quote.source,
            "created_at": moment,
            "verified_at": moment if is_live else None,
            "next_verify_at": moment + interval if is_live else moment,
            "verify_interval_s": interval,
        }
        return self._db.execute(OPEN_DEAL, opened).lastrowid

    def _improve(self, deal_id: int, quote: Quote, score: Score) -> None:
        is_live = quote.source == LIVE_SOURCE
        moment = now()
        improved = {
            "id": deal_id,
            "depart_date": quote.depart_date,
            "return_date": quote.return_date,
            "price": quote.price,
            "expected": score.expected,
            "z": score.z,
            "tier": self.tier(quote.price, score),
            "carrier": quote.carrier,
            "stops": quote.stops,
            "via": quote.via,
            "source": quote.source,
            "is_live": is_live,
            "moment": moment,
            "next_verify_at": moment + FIRST_VERIFY_INTERVAL_S if is_live else moment,
        }
        self._db.execute(IMPROVE_DEAL, improved)

    def _confirm(self, deal: Deal, price: float, score: Score) -> str:
        was_candidate = deal.state == "candidate"
        interval = deal.verify_interval_s
        confirmed = {
            "id": deal.id,
            "price": price,
            "expected": score.expected,
            "z": score.z,
            "tier": self.tier(price, score),
            "moment": now(),
            "interval_s": interval if was_candidate else min(interval * 2, MAX_VERIFY_INTERVAL_S),
        }
        self._db.execute(CONFIRM_DEAL, confirmed)
        return "live"

    def _record_miss(self, deal: Deal) -> str:
        misses = deal.misses + 1
        if misses >= MISSES_BEFORE_EXPIRY:
            return self.expire(deal.id, NO_LONGER_OFFERED)
        self._db.execute(
            "UPDATE deal SET misses = ?, next_verify_at = ? WHERE id = ?",
            (misses, now() + RETRY_AFTER_MISS_S, deal.id),
        )
        return deal.state


def _baseline_of(deal: Deal) -> Expectation:
    """The typical price and spread at opening, which later sightings of the deal cannot move."""
    log_typical = math.log(deal.expected)
    spread = (math.log(deal.price) - log_typical) / deal.z
    return Expectation(log_typical, spread, history=0)


def load_deal(db: Database, deal_id: int) -> Deal | None:
    return db.select_one(Deal, f"{SELECT_DEAL} WHERE id = ?", (deal_id,))
