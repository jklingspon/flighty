"""How the deals opened over a period ended, as a measure of false alarms."""

from dataclasses import dataclass
from itertools import groupby
from operator import attrgetter
from statistics import median

from flighty.clock import SECONDS_PER_DAY, now
from flighty.db import Database

WINDOW_DAYS = 30
OPENED_SINCE = (
    "SELECT opened_tier AS tier, opened_source AS source, created_at, verified_at, expired_at "
    "FROM deal WHERE created_at >= ? ORDER BY opened_tier, opened_source"
)


@dataclass(frozen=True)
class OpenedDeal:
    tier: str
    source: str
    created_at: int
    verified_at: int | None
    expired_at: int | None

    @property
    def is_confirmed(self) -> bool:
        """A live search after the deal was opened found its price still low."""
        return self.verified_at is not None and self.verified_at > self.created_at

    @property
    def life_s(self) -> int | None:
        return None if self.expired_at is None else self.expired_at - self.created_at


@dataclass(frozen=True)
class DealOutcomes:
    """Counts for one tier and source. The median life is that of the deals that have ended."""

    tier: str
    source: str
    opened: int
    confirmed: int
    expired_unconfirmed: int
    unchecked: int
    median_life_s: int | None

    @property
    def false_alarm_share(self) -> float | None:
        checked = self.confirmed + self.expired_unconfirmed
        return self.expired_unconfirmed / checked if checked else None


def deal_outcomes(db: Database, days: int = WINDOW_DAYS) -> list[DealOutcomes]:
    """One row per tier and source with which the deals of the last days were opened."""
    opened = db.select(OpenedDeal, OPENED_SINCE, (now() - days * SECONDS_PER_DAY,))
    by_tier_and_source = groupby(opened, key=attrgetter("tier", "source"))
    return [_outcomes(tier, source, list(deals)) for (tier, source), deals in by_tier_and_source]


def _outcomes(tier: str, source: str, deals: list[OpenedDeal]) -> DealOutcomes:
    confirmed = [deal for deal in deals if deal.is_confirmed]
    unconfirmed = [deal for deal in deals if not deal.is_confirmed]
    expired_unconfirmed = [deal for deal in unconfirmed if deal.expired_at is not None]
    lives_s = [deal.life_s for deal in deals if deal.life_s is not None]
    return DealOutcomes(
        tier=tier,
        source=source,
        opened=len(deals),
        confirmed=len(confirmed),
        expired_unconfirmed=len(expired_unconfirmed),
        unchecked=len(unconfirmed) - len(expired_unconfirmed),
        median_life_s=int(median(lives_s)) if lives_s else None,
    )
