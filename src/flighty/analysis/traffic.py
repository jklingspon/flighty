"""Ranks airports by size and traffic."""

from collections.abc import Iterable

from flighty.db import Database, placeholders
from flighty.providers.google import MAX_AIRPORTS_PER_SIDE

EXPLORE_SOURCE = "google-explore"
LARGE = "large"
LISTINGS_PER_AIRPORT = (
    "SELECT destination AS code, COUNT(*) AS n FROM observation WHERE source = ? "
    "GROUP BY destination"
)
FARES_PER_ORIGIN = "SELECT origin AS code, COUNT(*) AS n FROM fare GROUP BY origin"


def main_airports_first(db: Database, airports: Iterable[str]) -> list[str]:
    """Large airports first, then by how often a search of a whole region has listed each.

    Regional searches rarely list a home airport, so those follow the number of fares from each.
    """
    codes = list(airports)
    large = _large_airports(db, codes)
    listings = _counts(db, LISTINGS_PER_AIRPORT, EXPLORE_SOURCE)
    fares = _counts(db, FARES_PER_ORIGIN)

    def rank(code: str) -> tuple[bool, int, int, str]:
        return (code not in large, -listings.get(code, 0), -fares.get(code, 0), code)

    return sorted(codes, key=rank)


def main_for_one_search(db: Database, airports: Iterable[str]) -> tuple[str, ...]:
    """As many of the main airports as one Google search accepts."""
    return tuple(main_airports_first(db, airports)[:MAX_AIRPORTS_PER_SIDE])


def _large_airports(db: Database, codes: list[str]) -> set[str]:
    rows = db.query(
        f"SELECT iata FROM airport WHERE size = ? AND iata IN ({placeholders(codes)})",
        (LARGE, *codes),
    )
    return {row["iata"] for row in rows}


def _counts(db: Database, sql: str, *params: str) -> dict[str, int]:
    return {row["code"]: row["n"] for row in db.query(sql, params)}
