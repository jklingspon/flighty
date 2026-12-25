"""Hunts: searches reserved for a watch rule, coarse over its dates, finer near the cheapest."""

import random
from datetime import date, timedelta

from flighty.alerts.rules import WatchRule
from flighty.analysis.traffic import busiest_for_one_search
from flighty.clock import (
    SECONDS_PER_DAY,
    date_pair,
    days_from_today,
    nights_between,
    now,
    today,
)
from flighty.config import Settings
from flighty.db import Database, named, upsert_into
from flighty.db.rows import HuntCell
from flighty.providers import SearchRequest, cheapest
from flighty.scan import jobs
from flighty.scan.jobs import FinishedSearch
from flighty.trip import ONE_WAY, ROUND_TRIP

HUNT_TAG = "hunt:"
HUNT_PRIORITY = 3.0
GRID_STEP_DAYS = 7
LONGEST_STAY_NIGHTS = 60
CHEAPEST_REFINED = 3
DAY_SHIFTS = (-3, -2, -1, 1, 2, 3)
NIGHT_SHIFTS = (-2, -1, 1, 2)
RECHECK_AFTER_S = SECONDS_PER_DAY
NO_RETURN = None
STORE_CELL = upsert_into(
    HuntCell.TABLE, HuntCell.column_names(), key=("rule_id", "depart_date", "return_date")
)
Cell = tuple[str, str]


def advance(db: Database, rule: WatchRule, settings: Settings) -> int:
    """Queues the rule's next round of searches once its previous round has finished."""
    tag = f"{HUNT_TAG}{rule.id}"
    if jobs.is_queued(db, tag):
        return 0
    cells = _next_cells(db, rule, settings)[: settings.get("hunt.searches_per_round")]
    origins = busiest_for_one_search(db, rule.origins, "origin")
    destinations = busiest_for_one_search(db, rule.destinations, "destination")
    requests = [
        SearchRequest(origins, destinations, depart_date, return_date, rule.max_stops)
        for depart_date, return_date in cells
    ]
    jobs.enqueue_searches(db, requests, HUNT_PRIORITY, tag)
    return len(cells)


def record(db: Database, search: FinishedSearch) -> None:
    """Stores the cheapest price a hunt search found for its date pair."""
    if not search.tag.startswith(HUNT_TAG):
        return
    best = cheapest(search.quotes)
    cell = HuntCell(
        rule_id=int(search.tag.removeprefix(HUNT_TAG)),
        depart_date=search.request.depart_date,
        return_date=search.request.return_date,
        price=best.price if best else None,
        origin=best.origin if best else "",
        destination=best.destination if best else "",
        t_depart=best.t_depart if best else "",
        flight_numbers=best.flight_numbers if best else "",
        searched_at=now(),
    )
    db.execute(STORE_CELL, named(cell))


def forget_stale(db: Database) -> None:
    """Drops date pairs that have departed and those of deleted rules."""
    with db.transaction():
        db.execute("DELETE FROM hunt_cell WHERE depart_date < ?", (today().isoformat(),))
        db.execute("DELETE FROM hunt_cell WHERE rule_id NOT IN (SELECT id FROM watch_rule)")


def coarse_cells(rule: WatchRule, settings: Settings) -> list[Cell]:
    first, last = _window(rule, settings)
    days = range(0, max((last - first).days, 0) + 1, GRID_STEP_DAYS)
    departures = [first + timedelta(days=offset) for offset in days]
    return [date_pair(depart, nights) for depart in departures for nights in _stays(rule)]


def _next_cells(db: Database, rule: WatchRule, settings: Settings) -> list[Cell]:
    searched = _searched(db, rule.id)
    fresh_after = now() - RECHECK_AFTER_S
    unsearched = [cell for cell in coarse_cells(rule, settings) if cell not in searched]
    if unsearched:
        random.shuffle(unsearched)
        return unsearched
    finer = [cell for cell in _near_cheapest(db, rule, settings) if cell not in searched]
    if finer:
        return finer
    return sorted(
        (cell for cell, searched_at in searched.items() if searched_at < fresh_after),
        key=searched.get,
    )


def _near_cheapest(db: Database, rule: WatchRule, settings: Settings) -> list[Cell]:
    rows = db.query(
        "SELECT depart_date, return_date FROM hunt_cell WHERE rule_id = ? AND price IS NOT NULL "
        "ORDER BY price LIMIT ?",
        (rule.id, CHEAPEST_REFINED),
    )
    first, last = _window(rule, settings)
    neighbors = [
        cell for row in rows for cell in _neighbors(row["depart_date"], row["return_date"])
    ]
    return [cell for cell in dict.fromkeys(neighbors) if _allowed(rule, cell, first, last)]


def _neighbors(depart_date: str, return_date: str) -> list[Cell]:
    depart = date.fromisoformat(depart_date)
    if not return_date:
        return [date_pair(depart + timedelta(days=shift), NO_RETURN) for shift in DAY_SHIFTS]
    nights = nights_between(depart_date, return_date)
    moved = [date_pair(depart + timedelta(days=shift), nights) for shift in DAY_SHIFTS]
    resized = [date_pair(depart, nights + shift) for shift in NIGHT_SHIFTS]
    return moved + resized


def _allowed(rule: WatchRule, cell: Cell, first: date, last: date) -> bool:
    depart_date, return_date = cell
    if not first <= date.fromisoformat(depart_date) <= last:
        return False
    if not return_date:
        return True
    nights = nights_between(depart_date, return_date)
    return max(rule.min_nights, 1) <= nights <= rule.max_nights


def _window(rule: WatchRule, settings: Settings) -> tuple[date, date]:
    earliest = days_from_today(settings.get("trip.min_lead_days"))
    latest = days_from_today(settings.get("trip.horizon_days"))
    first = max(date.fromisoformat(rule.depart_from), earliest) if rule.depart_from else earliest
    last = min(date.fromisoformat(rule.depart_to), latest) if rule.depart_to else latest
    return first, last


def _stays(rule: WatchRule) -> list[int | None]:
    """A short, a middle and a long stay inside the rule's bounds, plus one way when allowed."""
    shortest = max(rule.min_nights, 1)
    longest = max(min(rule.max_nights, LONGEST_STAY_NIGHTS), shortest)
    round_trips = sorted({shortest, (shortest + longest) // 2, longest})
    if rule.trip == ONE_WAY:
        return [NO_RETURN]
    return round_trips if rule.trip == ROUND_TRIP else [*round_trips, NO_RETURN]


def _searched(db: Database, rule_id: int) -> dict[Cell, int]:
    rows = db.query(
        "SELECT depart_date, return_date, searched_at FROM hunt_cell WHERE rule_id = ?", (rule_id,)
    )
    return {(row["depart_date"], row["return_date"]): row["searched_at"] for row in rows}
