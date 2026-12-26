"""Ranks airports by how much is known to fly there."""

from collections.abc import Iterable

from flighty.db import Database
from flighty.geo import AirportIndex
from flighty.providers.google import MAX_AIRPORTS_PER_SIDE

EXPLORE_SOURCE = "google-explore"
LARGE = "large"
LISTINGS_PER_AIRPORT = (
    "SELECT destination AS code, COUNT(*) AS listings FROM observation "
    "WHERE source = ? GROUP BY destination"
)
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


def main_airports_first(db: Database, index: AirportIndex, airports: Iterable[str]) -> list[str]:
    """Large airports first, then by how often a search of a whole region has listed each.

    Stored fares would rank an airport by how often flighty itself chose to search it.
    """
    listings = {
        row["code"]: row["listings"] for row in db.query(LISTINGS_PER_AIRPORT, (EXPLORE_SOURCE,))
    }

    def rank(code: str) -> tuple[bool, int, str]:
        airport = index.get(code)
        is_small = airport is None or airport.size != LARGE
        return (is_small, -listings.get(code, 0), code)

    return sorted(airports, key=rank)


def busiest_for_one_search(db: Database, airports: Iterable[str], role: str) -> tuple[str, ...]:
    """As many of the busiest airports as one search accepts."""
    return tuple(busiest_first(db, airports, role)[:MAX_AIRPORTS_PER_SIDE])
