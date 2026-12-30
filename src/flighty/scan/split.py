"""Split tickets: prices a hunt's best dates as two one-ways and as a detour through a hub.

A hub detour joins a round trip to a far-side hub with a separate round trip onward.
"""

from dataclasses import dataclass, replace
from operator import attrgetter

from flighty.alerts.rules import WatchRule
from flighty.analysis.traffic import main_for_one_search
from flighty.clock import SECONDS_PER_DAY, days_later, now, today
from flighty.config import Settings
from flighty.db import Database, named, upsert_into
from flighty.db.rows import SplitPart
from flighty.geo import AirportIndex
from flighty.geo.zones import departure_zone
from flighty.providers import SearchRequest, cheapest
from flighty.scan import jobs
from flighty.scan.jobs import FinishedSearch

SPLIT_TAG = "split:"
SPLIT_PRIORITY = 3.2
ONE_WAYS = "one-ways"
CELLS_PRICED = 2
HUBS_PER_RULE = 3
HUB_RADIUS_KM = 4500
HUB_ARRIVAL_BUFFER_DAYS = 2
HUB_RETURN_BUFFER_DAYS = 1
MIN_SAVING_RATIO = 0.15
MIN_SAVING_USD = 75
REPRICE_AFTER_S = SECONDS_PER_DAY
PARTS_PER_PLAN = 2
PART_KEY = ("rule_id", "depart_date", "return_date", "plan", "part")
STORE_PART = upsert_into(SplitPart.TABLE, SplitPart.column_names(), key=PART_KEY)
PRICED_PARTS = (
    f"SELECT {SplitPart.columns('split_part')}, hunt_cell.price AS through_price FROM split_part "
    "JOIN hunt_cell USING (rule_id, depart_date, return_date) "
    "WHERE split_part.price IS NOT NULL AND hunt_cell.price IS NOT NULL "
    "ORDER BY rule_id, depart_date, return_date, plan, part"
)
IS_PART_FRESH = (
    "SELECT 1 FROM split_part WHERE rule_id = :rule_id AND depart_date = :depart_date "
    "AND return_date = :return_date AND plan = :plan AND part = :part "
    "AND searched_at > :fresh_after"
)
Cell = tuple[str, str]


@dataclass(frozen=True)
class Sides:
    """The airports a rule's split searches run between."""

    origins: tuple[str, ...]
    destinations: tuple[str, ...]
    hubs: list[str]


@dataclass(frozen=True)
class Part:
    plan: str
    name: str
    origins: tuple[str, ...]
    destinations: tuple[str, ...]
    depart_date: str
    return_date: str


@dataclass(frozen=True)
class PricedPart(SplitPart):
    """A priced part beside the through fare of its date pair."""

    through_price: float
    zone: str = ""


@dataclass(frozen=True)
class SplitPlan:
    depart_date: str
    return_date: str
    plan: str
    total: float
    through_price: float
    saving: float
    parts: list[PricedPart]

    @property
    def is_worth_showing(self) -> bool:
        return self.saving >= max(MIN_SAVING_USD, self.through_price * MIN_SAVING_RATIO)


def advance(db: Database, index: AirportIndex, rule: WatchRule, settings: Settings) -> int:
    """Queues split-ticket searches for the rule's cheapest round-trip date pairs."""
    cells = _cells_to_price(db, rule.id)
    if not cells:
        return 0
    sides = Sides(
        origins=main_for_one_search(db, rule.origins),
        destinations=main_for_one_search(db, rule.destinations),
        hubs=_hubs(index, rule, settings),
    )
    queued = 0
    with db.transaction():
        for cell in cells:
            for part in _parts(sides, *cell):
                queued += _enqueue(db, rule, cell, part)
    return queued


def record(db: Database, search: FinishedSearch) -> None:
    """Stores the cheapest price found for one part of a split plan."""
    if not search.tag.startswith(SPLIT_TAG):
        return
    rule_id, depart_date, return_date, plan, name = search.tag.removeprefix(SPLIT_TAG).split("|")
    best = cheapest(search.quotes)
    part = SplitPart(
        rule_id=int(rule_id),
        depart_date=depart_date,
        return_date=return_date,
        plan=plan,
        part=name,
        price=best.price if best else None,
        origin=best.origin if best else "",
        destination=best.destination if best else "",
        part_depart=best.depart_date if best else "",
        part_return=best.return_date if best else "",
        t_depart=best.t_depart if best else "",
        flight_numbers=best.flight_numbers if best else "",
        searched_at=now(),
    )
    db.execute(STORE_PART, named(part))


def savings_by_rule(db: Database) -> dict[int, list[SplitPlan]]:
    """Each rule's complete split plans that clearly beat the through fare, cheapest first."""
    parts_by_plan: dict[tuple, list[PricedPart]] = {}
    for part in db.select(PricedPart, PRICED_PARTS):
        key = (part.rule_id, part.depart_date, part.return_date, part.plan)
        parts_by_plan.setdefault(key, []).append(part)
    complete = [parts for parts in parts_by_plan.values() if len(parts) == PARTS_PER_PLAN]
    worthwhile = [plan for plan in map(_plan, complete) if plan.is_worth_showing]
    by_rule: dict[int, list[SplitPlan]] = {}
    for plan in sorted(worthwhile, key=attrgetter("total")):
        by_rule.setdefault(plan.parts[0].rule_id, []).append(plan)
    return by_rule


def forget_stale(db: Database) -> None:
    """Drops parts whose trip has departed and those of deleted rules."""
    with db.transaction():
        db.execute("DELETE FROM split_part WHERE depart_date < ?", (today().isoformat(),))
        db.execute("DELETE FROM split_part WHERE rule_id NOT IN (SELECT id FROM watch_rule)")


def _plan(parts: list[PricedPart]) -> SplitPlan:
    first = parts[0]
    total = sum(part.price for part in parts)
    return SplitPlan(
        depart_date=first.depart_date,
        return_date=first.return_date,
        plan=first.plan,
        total=total,
        through_price=first.through_price,
        saving=first.through_price - total,
        parts=[replace(part, zone=departure_zone(part.origin, part.part_depart)) for part in parts],
    )


def _cells_to_price(db: Database, rule_id: int) -> list[Cell]:
    rows = db.query(
        "SELECT depart_date, return_date FROM hunt_cell WHERE rule_id = ? AND price IS NOT NULL "
        "AND return_date != '' ORDER BY price LIMIT ?",
        (rule_id, CELLS_PRICED),
    )
    return [(row["depart_date"], row["return_date"]) for row in rows]


def _parts(sides: Sides, depart_date: str, return_date: str) -> list[Part]:
    origins, destinations = sides.origins, sides.destinations
    parts = [
        Part(ONE_WAYS, "out", origins, destinations, depart_date, ""),
        Part(ONE_WAYS, "back", destinations, origins, return_date, ""),
    ]
    onward_depart = days_later(depart_date, HUB_ARRIVAL_BUFFER_DAYS)
    onward_return = days_later(return_date, -HUB_RETURN_BUFFER_DAYS)
    if onward_depart >= onward_return:
        return parts
    for hub in sides.hubs:
        parts.append(Part(hub, "long", origins, (hub,), depart_date, return_date))
        parts.append(Part(hub, "onward", (hub,), destinations, onward_depart, onward_return))
    return parts


def _hubs(index: AirportIndex, rule: WatchRule, settings: Settings) -> list[str]:
    """Configured hubs near the destination and on the far side of the trip from the origin."""
    target = min(rule.destinations)
    home = min(rule.origins)
    candidates = [code.strip() for code in settings.get("split.hubs").split(",")]
    distances = {hub: index.distance_km(hub, target) for hub in candidates}
    home_distance = index.distance_km(home, target) or 0
    near = [
        hub
        for hub in candidates
        if hub not in rule.destinations
        and distances[hub] is not None
        and distances[hub] <= min(HUB_RADIUS_KM, home_distance / 2)
    ]
    return sorted(near, key=distances.get)[:HUBS_PER_RULE]


def _enqueue(db: Database, rule: WatchRule, cell: Cell, part: Part) -> bool:
    """True when the part was queued, which a queued or freshly priced part is not."""
    depart_date, return_date = cell
    tag = "|".join((f"{SPLIT_TAG}{rule.id}", depart_date, return_date, part.plan, part.name))
    stored_part = {
        "rule_id": rule.id,
        "depart_date": depart_date,
        "return_date": return_date,
        "plan": part.plan,
        "part": part.name,
        "fresh_after": now() - REPRICE_AFTER_S,
    }
    is_fresh = db.scalar(IS_PART_FRESH, stored_part)
    if is_fresh or jobs.is_queued(db, tag):
        return False
    request = SearchRequest(
        part.origins, part.destinations, part.depart_date, part.return_date, rule.max_stops
    )
    jobs.enqueue_search(db, request, SPLIT_PRIORITY, tag)
    return True
