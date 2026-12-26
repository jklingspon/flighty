"""How dear each month is for every destination group, against the group's price over the year."""

import math
from collections import defaultdict

from flighty.api import schemas
from flighty.app import App
from flighty.db.rows import MonthOffset
from flighty.geo.groups import load_groups

MIN_TRIPS = 8
MONTHS = tuple(f"{month:02d}" for month in range(1, 13))


def season_board(app: App, kind: str) -> list[schemas.GroupSeason]:
    """Groups with at least one priced month, in the order of the Setup view."""
    by_airport: dict[str, list[MonthOffset]] = defaultdict(list)
    query = f"SELECT {MonthOffset.columns()} FROM month_offset WHERE kind = ?"
    for offset in app.db.select(MonthOffset, query, (kind,)):
        by_airport[offset.place].append(offset)
    board = []
    for group in load_groups(app.db, app.index, role="destination"):
        offsets = [offset for airport in group.airports for offset in by_airport[airport]]
        months = [_month(month, offsets) for month in MONTHS]
        if group.enabled and any(month.change is not None for month in months):
            board.append(schemas.GroupSeason(group=group.name, months=months))
    return board


def _month(month: str, offsets: list[MonthOffset]) -> schemas.SeasonMonth:
    """The change is an average over the group's airports, weighted by the trips behind each."""
    in_month = [offset for offset in offsets if offset.month == month]
    trips = sum(offset.trips for offset in in_month)
    if trips < MIN_TRIPS:
        return schemas.SeasonMonth(month=month, change=None, trips=trips)
    mean_log = sum(offset.measured * offset.trips for offset in in_month) / trips
    return schemas.SeasonMonth(month=month, change=math.expm1(mean_log), trips=trips)
