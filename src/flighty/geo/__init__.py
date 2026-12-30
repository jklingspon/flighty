"""Airport reference data, distances and group resolution."""

import math
from dataclasses import dataclass
from typing import ClassVar

from flighty.db import Database, TableRow

EARTH_RADIUS_KM = 6371.0
IATA_CODE_LENGTH = 3
SHORTEST_PRICED_KM = 50.0
CONTINENT_NAMES = {
    "AF": "Africa",
    "AS": "Asia",
    "EU": "Europe",
    "NA": "North America",
    "OC": "Oceania",
    "SA": "South America",
}


@dataclass(frozen=True)
class Airport(TableRow):
    TABLE: ClassVar[str] = "airport"

    iata: str
    name: str
    city: str
    country_code: str
    country: str
    continent: str
    lat: float
    lon: float
    size: str
    region: str = ""


class AirportIndex:
    """In-memory lookup over the airport table."""

    def __init__(self, airports: list[Airport]) -> None:
        self._by_code = {airport.iata: airport for airport in airports}

    @classmethod
    def load(cls, db: Database) -> "AirportIndex":
        return cls(db.select(Airport, f"SELECT {Airport.columns()} FROM airport"))

    def __contains__(self, iata: str) -> bool:
        return iata in self._by_code

    def get(self, iata: str) -> Airport | None:
        return self._by_code.get(iata)

    def all(self) -> list[Airport]:
        return list(self._by_code.values())

    def distance_km(self, origin: str, destination: str) -> float | None:
        start = self.get(origin)
        end = self.get(destination)
        if start is None or end is None:
            return None
        return great_circle_km(start.lat, start.lon, end.lat, end.lon)

    def search(self, text: str, limit: int = 12) -> list[Airport]:
        needle = text.strip().lower()
        if not needle:
            return []
        exact = self.get(needle.upper())
        matches = [airport for airport in self.all() if _mentions(airport, needle)]
        matches.sort(key=_size_rank)
        ordered = ([exact] if exact else []) + [found for found in matches if found != exact]
        return ordered[:limit]


def great_circle_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    half_dphi = (phi2 - phi1) / 2
    half_dlambda = math.radians(lon2 - lon1) / 2
    haversine = (
        math.sin(half_dphi) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(half_dlambda) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(haversine))


def log_km(km: float) -> float:
    return math.log(max(km, SHORTEST_PRICED_KM))


def _mentions(airport: Airport, needle: str) -> bool:
    haystack = f"{airport.iata} {airport.city} {airport.name} {airport.country}".lower()
    return needle in haystack


def _size_rank(airport: Airport) -> int:
    return {"large": 0, "medium": 1}.get(airport.size, 2)
