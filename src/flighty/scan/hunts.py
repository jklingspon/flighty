"""Hunts: searches reserved for a watch rule, coarse over its dates, finer near the cheapest."""

import random
from datetime import date, timedelta

from flighty.alerts.rules import WatchRule
from flighty.analysis.traffic import main_for_one_search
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
GRID_STEP_DAYS = 5
STAYS_NIGHTS = (4, 7, 10, 14, 21)
CHEAPEST_REFINED = 3
DAY_SHIFTS = (-3, -2, -1, 1, 2, 3)
NIGHT_SHIFTS = (-2, -1, 1, 2)
RECHECKED_DAILY = 40
CHEAP_RECHECK_AFTER_S = SECONDS_PER_DAY
DEAR_RECHECK_AFTER_S = 7 * SECONDS_PER_DAY
NO_RETURN = None
ANY_STAY = 365
STORE_CELL = upsert_into(
    HuntCell.TABLE, HuntCell.column_names(), key=("rule_id", "depart_date", "return_date")
)
DUE_AGAIN = (
    "SELECT depart_date, return_date FROM (SELECT *, ROW_NUMBER() OVER "
    "(ORDER BY price IS NULL, price) AS price_rank FROM hunt_cell WHERE rule_id = :rule_id) "
    "WHERE searched_at < CASE WHEN price_rank <= :cheap THEN :cheap_since ELSE :dear_since END "
    "ORDER BY searched_at"
)
Cell = tuple[str, str]


def advance(db: Database, rule: WatchRule, settings: Settings) -> int:
    """Queues the rule's next round of searches once its previous round has finished."""
    tag = f"{HUNT_TAG}{rule.id}"
    if jobs.is_queued(db, tag):
        return 0
    cells = _next_cells(db, rule, settings)[: settings.get("hunt.searches_per_round")]
    origins = main_for_one_search(db, rule.origins)
    destinations = main_for_one_search(db, rule.destinations)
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
    return cells_between(rule, *_window(rule, settings))


def cells_between(rule: WatchRule, first: date, last: date) -> list[Cell]:
    """The date pairs the rule allows, on every fifth day of the period."""
    days = [first + timedelta(days=offset) for offset in range((last - first).days + 1)]
    pairs = [
        date_pair(depart, nights) for depart in _grid_days(rule, days) for nights in _stays(rule)
    ]
    return [cell for cell in pairs if rule.allows_dates(*cell)]


def _grid_days(rule: WatchRule, days: list[date]) -> list[date]:
    """Fixed days of the calendar, so the grid stays where it is from one day to the next."""
    if rule.limits.weekdays:
        return days
    return [day for day in days if day.toordinal() % GRID_STEP_DAYS == 0] or days[:1]


def _next_cells(db: Database, rule: WatchRule, settings: Settings) -> list[Cell]:
    searched = _searched(db, rule.id)
    unsearched = [cell for cell in coarse_cells(rule, settings) if cell not in searched]
    if unsearched:
        random.shuffle(unsearched)
        return unsearched
    finer = [cell for cell in _near_cheapest(db, rule, settings) if cell not in searched]
    if finer:
        return finer
    return [cell for cell in _due_again(db, rule.id) if rule.allows_dates(*cell)]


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
    is_same_day = depart_date == return_date
    return not is_same_day and rule.allows_dates(depart_date, return_date)


def _window(rule: WatchRule, settings: Settings) -> tuple[date, date]:
    earliest = days_from_today(settings.get("trip.min_lead_days"))
    latest = days_from_today(settings.get("trip.horizon_days"))
    first = max(date.fromisoformat(rule.depart_from), earliest) if rule.depart_from else earliest
    last = min(date.fromisoformat(rule.depart_to), latest) if rule.depart_to else latest
    return first, last


def _stays(rule: WatchRule) -> list[int | None]:
    """The usual stays and the rule's own bounds that it allows, plus one way when allowed."""
    bounds = {nights for nights in (rule.min_nights, rule.max_nights) if 0 < nights < ANY_STAY}
    allowed = range(rule.min_nights, rule.max_nights + 1)
    round_trips = sorted(nights for nights in {*STAYS_NIGHTS, *bounds} if nights in allowed)
    if rule.trip == ONE_WAY:
        return [NO_RETURN]
    return round_trips if rule.trip == ROUND_TRIP else [*round_trips, NO_RETURN]


def _due_again(db: Database, rule_id: int) -> list[Cell]:
    """The cheapest date pairs a day after their last search, and the others after a week."""
    rows = db.query(
        DUE_AGAIN,
        {
            "rule_id": rule_id,
            "cheap": RECHECKED_DAILY,
            "cheap_since": now() - CHEAP_RECHECK_AFTER_S,
            "dear_since": now() - DEAR_RECHECK_AFTER_S,
        },
    )
    return [(row["depart_date"], row["return_date"]) for row in rows]


def _searched(db: Database, rule_id: int) -> dict[Cell, int]:
    rows = db.query(
        "SELECT depart_date, return_date, searched_at FROM hunt_cell WHERE rule_id = ?", (rule_id,)
    )
    return {(row["depart_date"], row["return_date"]): row["searched_at"] for row in rows}
