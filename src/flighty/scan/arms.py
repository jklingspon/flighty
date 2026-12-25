"""Scan arms, drawn by the share of their group and then by Thompson sampling within it."""

import random
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import product

import numpy as np

from flighty.clock import SECONDS_PER_HOUR, days_from_today, now
from flighty.config import Settings
from flighty.db import Database
from flighty.geo.groups import ANYWHERE, WatchGroup
from flighty.providers.google import MAX_AIRPORTS_PER_SIDE, REGIONS
from flighty.scan.trip_length import sample_nights
from flighty.trip import KINDS, ONE_WAY, ROUND_TRIP

EXPLORE_LANE = "google-explore"
EXPLORE = "explore"
GROUP = "group"
SKIPLAGGED_ANYWHERE = "skiplagged-anywhere"
SKIPLAGGED_ROUTE = "skiplagged-route"
POSTERIOR_MEMORY = 0.98
MAX_AGE_BOOST = 3.0
HUB_BOOST = 8.0
LONGEST_MONTH_DAYS = 31
UNTRIED_ARM = (1.0, 1.0, 0)


@dataclass(frozen=True)
class Arm:
    id: str
    lane: str
    kind: str
    origins: tuple[str, ...]
    destinations: tuple[str, ...]
    region: str
    month: str
    round_trip: bool
    weight: float
    pool: str = ""
    share: float = 1.0


def build_arms(
    groups: list[WatchGroup], settings: Settings, hubs: frozenset[str] = frozenset()
) -> list[Arm]:
    """Hubs are the airports Explore lists, and they get most of a group's searches.

    An arm's pool is its pair of groups, or its origin group and region. The share decides how
    often the pool is drawn, whatever its number of arms, and the weight ranks arms within it.
    """
    months = _months(settings)
    origin_groups = _active(groups, "origin")
    targets = _active(groups, "destination")
    arms: list[Arm] = []
    for origin_group in origin_groups:
        arms += _explore_arms(origin_group, targets, months)
        arms += _group_arms(origin_group, targets, months, hubs)
        arms += _skiplagged_arms(origin_group, targets, months, hubs)
    return arms


def pick_arm(db: Database, arms: list[Arm], max_age_h: float) -> Arm | None:
    if not arms:
        return None
    candidates = _draw_pool(arms)
    stats = _load_stats(db)
    known = np.array([stats.get(arm.id, UNTRIED_ARM) for arm in candidates])
    alphas, betas, last_runs = known.T
    weights = np.array([arm.weight for arm in candidates])
    age_h = (now() - last_runs) / SECONDS_PER_HOUR
    age_boost = 1.0 + np.minimum(age_h / max_age_h, MAX_AGE_BOOST)
    draws = np.random.default_rng().beta(alphas, betas)
    return candidates[int(np.argmax(draws * weights * age_boost))]


def record_outcome(db: Database, arm_id: str, hit: bool) -> None:
    """Moves the arm's posterior toward the outcome while older outcomes fade."""
    gain = 1.0 if hit else 0.0
    db.execute(
        "INSERT INTO scan_arm(id, alpha, beta, runs, hits, last_run) "
        "VALUES (:id, 1 + :gain, 2 - :gain, 1, :hit, :now) "
        "ON CONFLICT(id) DO UPDATE SET alpha = 1 + (alpha - 1) * :memory + :gain, "
        "beta = 1 + (beta - 1) * :memory + 1 - :gain, "
        "runs = runs + 1, hits = hits + :hit, last_run = :now",
        {"id": arm_id, "gain": gain, "hit": int(hit), "memory": POSTERIOR_MEMORY, "now": now()},
    )


def explore_hubs(db: Database) -> frozenset[str]:
    """The airports Explore has listed as destinations."""
    rows = db.query(
        "SELECT DISTINCT destination FROM observation WHERE source = ?", (EXPLORE_LANE,)
    )
    return frozenset(row["destination"] for row in rows)


def pick_dates(arm: Arm, settings: Settings) -> tuple[str, str]:
    depart = _random_day_in_month(arm.month, settings)
    if not arm.round_trip:
        return depart.isoformat(), ""
    return depart.isoformat(), (depart + timedelta(days=sample_nights(settings))).isoformat()


def _draw_pool(arms: list[Arm]) -> list[Arm]:
    shares = {arm.pool: arm.share for arm in arms}
    (drawn,) = random.choices(list(shares), weights=list(shares.values()))
    return [arm for arm in arms if arm.pool == drawn]


def _active(groups: list[WatchGroup], role: str) -> list[WatchGroup]:
    return [group for group in groups if group.role == role and group.enabled and group.airports]


def _months(settings: Settings) -> dict[str, float]:
    """The months of the horizon, each weighted by the part of it that lies inside."""
    first = days_from_today(settings.get("trip.min_lead_days"))
    last = days_from_today(settings.get("trip.horizon_days"))
    months = {}
    cursor = date(first.year, first.month, 1)
    while cursor <= last:
        month = f"{cursor.year:04d}-{cursor.month:02d}"
        months[month] = (_days_after_first(month, settings) + 1) / LONGEST_MONTH_DAYS
        cursor = date(cursor.year + cursor.month // 12, cursor.month % 12 + 1, 1)
    return months


def _random_day_in_month(month: str, settings: Settings) -> date:
    first, _ = _bounds_in_month(month, settings)
    return first + timedelta(days=random.randint(0, _days_after_first(month, settings)))


def _days_after_first(month: str, settings: Settings) -> int:
    first, last = _bounds_in_month(month, settings)
    return max((last - first).days, 0)


def _bounds_in_month(month: str, settings: Settings) -> tuple[date, date]:
    """The first and last day of the month that lie within the travel horizon."""
    year, month_number = (int(part) for part in month.split("-"))
    earliest = days_from_today(settings.get("trip.min_lead_days"))
    latest = days_from_today(settings.get("trip.horizon_days"))
    first = date(year, month_number, 1)
    last = date(year, month_number, monthrange(year, month_number)[1])
    return max(first, earliest), min(last, latest)


def _region_weights(targets: list[WatchGroup]) -> dict[str, float]:
    weights = dict.fromkeys(REGIONS, 1.0)
    for group in targets:
        for continent in group.continents:
            weights[continent] = max(weights.get(continent, 1.0), group.weight)
    return weights


def _explore_arms(
    origin_group: WatchGroup, targets: list[WatchGroup], months: dict[str, float]
) -> list[Arm]:
    region_weights = _region_weights(targets).items()
    origins = origin_group.airports
    return [
        Arm(
            id=f"explore|{origin}|{region}|{month}|{ONE_WAY}",
            lane=EXPLORE_LANE,
            kind=EXPLORE,
            origins=(origin,),
            destinations=(),
            region=region,
            month=month,
            round_trip=False,
            weight=part_of_month,
            pool=f"{origin_group.id}>{region}",
            share=weight * origin_group.weight,
        )
        for (region, weight), origin, (month, part_of_month) in product(
            region_weights, origins, months.items()
        )
    ]


def _group_arms(
    origin_group: WatchGroup,
    targets: list[WatchGroup],
    months: dict[str, float],
    hubs: frozenset[str],
) -> list[Arm]:
    arms: list[Arm] = []
    for group in targets:
        arms += _arms_to_group(origin_group, group, months, hubs)
    return arms


def _arms_to_group(
    origin_group: WatchGroup, group: WatchGroup, months: dict[str, float], hubs: frozenset[str]
) -> list[Arm]:
    origins = origin_group.airports[:MAX_AIRPORTS_PER_SIDE]
    return [
        Arm(
            id=f"group|{origin_group.id}|{destination}|{month}|{kind}",
            lane="google",
            kind=GROUP,
            origins=origins,
            destinations=(destination,),
            region="",
            month=month,
            round_trip=kind == ROUND_TRIP,
            weight=part_of_month * _hub_boost(destination, hubs),
            pool=f"{origin_group.id}>{group.id}",
            share=group.weight * origin_group.weight,
        )
        for destination, (month, part_of_month), kind in product(
            group.airports, months.items(), KINDS
        )
    ]


def _skiplagged_arms(
    origin_group: WatchGroup,
    targets: list[WatchGroup],
    months: dict[str, float],
    hubs: frozenset[str],
) -> list[Arm]:
    arms = _skiplagged_anywhere_arms(origin_group, months)
    for group in targets:
        arms += _skiplagged_route_arms(origin_group, group, months, hubs)
    return arms


def _skiplagged_anywhere_arms(origin_group: WatchGroup, months: dict[str, float]) -> list[Arm]:
    return [
        Arm(
            id=f"skipany|{origin}|{month}",
            lane="skiplagged",
            kind=SKIPLAGGED_ANYWHERE,
            origins=(origin,),
            destinations=(),
            region=ANYWHERE,
            month=month,
            round_trip=False,
            weight=part_of_month,
            pool=f"{origin_group.id}>{ANYWHERE}",
            share=origin_group.weight,
        )
        for origin, (month, part_of_month) in product(origin_group.airports, months.items())
    ]


def _skiplagged_route_arms(
    origin_group: WatchGroup, group: WatchGroup, months: dict[str, float], hubs: frozenset[str]
) -> list[Arm]:
    return [
        Arm(
            id=f"skiproute|{origin}|{destination}|{month}",
            lane="skiplagged",
            kind=SKIPLAGGED_ROUTE,
            origins=(origin,),
            destinations=(destination,),
            region="",
            month=month,
            round_trip=False,
            weight=part_of_month * _hub_boost(destination, hubs),
            pool=f"{origin_group.id}>{group.id}",
            share=group.weight * origin_group.weight,
        )
        for origin, destination, (month, part_of_month) in product(
            origin_group.airports, group.airports, months.items()
        )
    ]


def _hub_boost(destination: str, hubs: frozenset[str]) -> float:
    return HUB_BOOST if destination in hubs else 1.0


def _load_stats(db: Database) -> dict[str, tuple[float, float, int]]:
    rows = db.query("SELECT id, alpha, beta, last_run FROM scan_arm")
    return {row["id"]: (row["alpha"], row["beta"], row["last_run"]) for row in rows}
