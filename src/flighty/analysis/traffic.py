"""Ranks airports by how many fares are stored for them."""

from collections.abc import Iterable

from flighty.db import Database
from flighty.providers.google import MAX_AIRPORTS_PER_SIDE

FARES_PER_AIRPORT = {
    "origin": "SELECT origin AS code, COUNT(*) AS fares FROM fare GROUP BY origin",
    "destination": "SELECT destination AS code, COUNT(*) AS fares FROM fare GROUP BY destination",
}


def busiest_first(db: Database, airports: Iterable[str], role: str) -> list[str]:
    """Most stored fares first, ties in code order. The role is origin or destination."""
    fare_counts = {row["code"]: row["fares"] for row in db.query(FARES_PER_AIRPORT[role])}

    def fewest_fares_last(code: str) -> tuple[int, str]:
        return (-fare_counts.get(code, 0), code)

    return sorted(airports, key=fewest_fares_last)


def busiest_for_one_search(db: Database, airports: Iterable[str], role: str) -> tuple[str, ...]:
    """As many of the busiest airports as one search accepts."""
    return tuple(busiest_first(db, airports, role)[:MAX_AIRPORTS_PER_SIDE])
