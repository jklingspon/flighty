"""Explore refusals in the probe log, by the shape of the request and by its spacing."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from itertools import pairwise

from flighty.clock import SECONDS_PER_DAY, now
from flighty.db import Database
from flighty.providers import probed_shape

MS_PER_SECOND = 1000
DAYS_PER_MONTH = 30
REST_BOUNDS_S = (5, 15, 60, 300)
LEAD_BOUNDS_MONTHS = (2, 4, 6, 8, 10)
EXPLORE_PROBES_SINCE = (
    "SELECT at, elapsed_ms, ok, purpose, label FROM probe_log "
    "WHERE at >= ? AND kind = 'explore' ORDER BY id"
)


@dataclass(frozen=True)
class ExploreProbe:
    at: int
    elapsed_ms: int
    ok: int
    purpose: str
    label: str

    @property
    def t_started(self) -> float:
        return self.at - self.elapsed_ms / MS_PER_SECOND

    @property
    def lead_months(self) -> int:
        depart = date.fromisoformat(probed_shape(self.label).depart_date)
        return (depart - datetime.fromtimestamp(self.at).date()).days // DAYS_PER_MONTH


@dataclass(frozen=True)
class RefusalShare:
    """How many of the probes that share one property were refused."""

    split: str
    value: str
    probes: int
    refused: int

    @property
    def share(self) -> float:
        return self.refused / self.probes


Trait = Callable[[ExploreProbe], str]
SHAPE_TRAITS: dict[str, Trait] = {
    "purpose": lambda probe: probe.purpose,
    "origin": lambda probe: probed_shape(probe.label).origins[0],
    "region": lambda probe: probed_shape(probe.label).targets[0],
    "cabin": lambda probe: probed_shape(probe.label).cabin,
    "months ahead": lambda probe: _banded(probe.lead_months, LEAD_BOUNDS_MONTHS),
}


def refusal_shares(db: Database, days: int) -> list[RefusalShare]:
    """The refused share of the Explore probes of the last days, split by shape and by spacing."""
    probes = db.select(ExploreProbe, EXPLORE_PROBES_SINCE, (now() - days * SECONDS_PER_DAY,))
    shares = []
    for split, trait in SHAPE_TRAITS.items():
        shares += _shares(split, [(trait(probe), probe) for probe in probes])
    followed = list(pairwise(probes))
    after = [(_outcome(before), probe) for before, probe in followed]
    rested = [(_rest_band(before, probe), probe) for before, probe in followed]
    return [*shares, *_shares("previous probe", after), *_shares("rest before, s", rested)]


def _shares(split: str, valued: list[tuple[str, ExploreProbe]]) -> list[RefusalShare]:
    values = sorted({value for value, _ in valued})
    return [_share(split, value, valued) for value in values]


def _share(split: str, value: str, valued: list[tuple[str, ExploreProbe]]) -> RefusalShare:
    outcomes = [probe.ok for found, probe in valued if found == value]
    return RefusalShare(split, value, len(outcomes), len(outcomes) - sum(outcomes))


def _outcome(probe: ExploreProbe) -> str:
    return "answered" if probe.ok else "refused"


def _rest_band(before: ExploreProbe, probe: ExploreProbe) -> str:
    return _banded(max(0, int(probe.t_started - before.at)), REST_BOUNDS_S)


def _banded(amount: int, bounds: tuple[int, ...]) -> str:
    """The band between two bounds that holds the amount, worded so that bands sort in order."""
    below = [bound for bound in bounds if amount < bound]
    if not below:
        return f"{bounds[-1]:>3} and more"
    lower = max((bound for bound in bounds if bound <= amount), default=0)
    return f"{lower:>3} to {below[0]}"
