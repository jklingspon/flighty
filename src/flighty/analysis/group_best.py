"""The most underpriced live one-way and round trip of each destination group."""

from collections.abc import Sequence
from dataclasses import dataclass
from operator import attrgetter

from flighty.clock import today
from flighty.db import Database, placeholders
from flighty.db.rows import Fare
from flighty.geo import AirportIndex
from flighty.geo.groups import enabled_airports, load_groups
from flighty.trip import KIND_SQL, ONE_WAY, ROUND_TRIP


@dataclass(frozen=True)
class GroupBest:
    group: str
    one_way: Fare | None
    round_trip: Fare | None

    @property
    def best_z(self) -> float:
        return min(fare.z for fare in (self.one_way, self.round_trip) if fare)


def group_bests(db: Database, index: AirportIndex) -> list[GroupBest]:
    """Groups with at least one scored live fare, most underpriced first."""
    origins = enabled_airports(db, index, "origin")
    found = [
        GroupBest(
            group.name,
            _best_fare(db, origins, group.airports, ONE_WAY),
            _best_fare(db, origins, group.airports, ROUND_TRIP),
        )
        for group in load_groups(db, index, role="destination")
        if group.enabled
    ]
    with_fares = [best for best in found if best.one_way or best.round_trip]
    return sorted(with_fares, key=attrgetter("best_z"))


def _best_fare(
    db: Database, origins: Sequence[str], destinations: Sequence[str], kind: str
) -> Fare | None:
    if not origins or not destinations:
        return None
    return db.select_one(
        Fare,
        f"SELECT {Fare.columns()} FROM fare "
        f"WHERE state = 'live' AND z IS NOT NULL AND {KIND_SQL} = ? "
        f"AND origin IN ({placeholders(origins)}) "
        f"AND destination IN ({placeholders(destinations)}) "
        "AND depart_date >= ? ORDER BY z LIMIT 1",
        (kind, *origins, *destinations, today().isoformat()),
    )
