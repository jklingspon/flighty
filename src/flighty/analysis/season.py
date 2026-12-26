"""How far each destination's prices move with the month of departure."""

from collections import defaultdict
from collections.abc import Iterable
from statistics import median

from flighty.analysis.insight import Route
from flighty.clock import SECONDS_PER_DAY, now
from flighty.db import Database, named, upsert_into
from flighty.db.rows import MonthOffset
from flighty.geo import AirportIndex
from flighty.providers import HORIZON_SOURCE
from flighty.trip import KIND_SQL

MIN_TRIPS_PER_ROUTE = 8
COUNTRY_CREDIT = 5
DESTINATION_CREDIT = 3
LOWEST_OFFSET = -0.15
HIGHEST_OFFSET = 0.5
HISTORY_DAYS = 120
MONTH = slice(5, 7)
STORE_OFFSET = upsert_into(
    MonthOffset.TABLE, MonthOffset.column_names(), key=("place", "kind", "month")
)
RESIDUALS = (
    f"WITH trip AS (SELECT origin, destination, {KIND_SQL} AS kind, depart_date, "
    "AVG(ln(price)) AS log_price FROM observation WHERE seen_at >= ? AND source != ? "
    "AND cabin = 'economy' GROUP BY origin, destination, depart_date, return_date) "
    "SELECT trip.destination, trip.kind, substr(trip.depart_date, 6, 2) AS month, "
    "trip.log_price - route_stat.median_log AS residual FROM trip "
    "JOIN route_stat USING (origin, destination, kind) WHERE route_stat.n >= ?"
)
PlaceMonth = tuple[str, str, str]


class Seasons:
    """The stored offsets. A destination without its own uses that of its country."""

    def __init__(self, db: Database, index: AirportIndex) -> None:
        stored = db.select(MonthOffset, f"SELECT {MonthOffset.columns()} FROM month_offset")
        self._offsets = {(found.place, found.kind, found.month): found.shift for found in stored}
        self._index = index

    def offset(self, route: Route, depart_date: str) -> float:
        """What to add to the log price that is typical for the route over the whole year."""
        _, destination, kind = route
        month = depart_date[MONTH]
        airport = self._index.get(destination)
        country = airport.country_code if airport else ""
        of_country = self._offsets.get((country, kind, month), 0.0)
        return self._offsets.get((destination, kind, month), of_country)


def refit_month_offsets(db: Database, index: AirportIndex) -> int:
    """Learns the offsets from recent prices and returns how many there are."""
    since = now() - HISTORY_DAYS * SECONDS_PER_DAY
    rows = db.query(RESIDUALS, (since, HORIZON_SOURCE, MIN_TRIPS_PER_ROUTE))
    by_destination: dict[PlaceMonth, list[float]] = defaultdict(list)
    by_country: dict[PlaceMonth, list[float]] = defaultdict(list)
    for destination, kind, month, residual in rows:
        if destination in index:
            by_destination[destination, kind, month].append(residual)
            by_country[index.get(destination).country_code, kind, month].append(residual)
    of_country = {
        key: _offset(key, residuals, 0.0, COUNTRY_CREDIT) for key, residuals in by_country.items()
    }
    of_destination = [
        _offset(
            (destination, kind, month),
            residuals,
            of_country[index.get(destination).country_code, kind, month].shift,
            DESTINATION_CREDIT,
        )
        for (destination, kind, month), residuals in by_destination.items()
    ]
    offsets = [*of_country.values(), *of_destination]
    _replace_all(db, offsets)
    return len(offsets)


def _offset(key: PlaceMonth, residuals: list[float], center: float, credit: int) -> MonthOffset:
    return MonthOffset(
        *key, _shrunk(residuals, center, credit), median(residuals), trips=len(residuals)
    )


def _shrunk(residuals: list[float], center: float, credit: int) -> float:
    """The median residual, pulled toward the center while few trips stand behind it.

    The offset can lower a typical price only a little, or a long sale would look normal.
    """
    weight = len(residuals) / (len(residuals) + credit)
    offset = weight * median(residuals) + (1 - weight) * center
    return max(LOWEST_OFFSET, min(HIGHEST_OFFSET, offset))


def _replace_all(db: Database, offsets: Iterable[MonthOffset]) -> None:
    with db.transaction():
        db.execute("DELETE FROM month_offset")
        db.executemany(STORE_OFFSET, [named(offset) for offset in offsets])
