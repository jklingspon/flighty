"""Watch groups: named sets of airports given as codes, cities, countries or continents."""

from collections.abc import Callable
from dataclasses import dataclass

from flighty.db import Database
from flighty.db.rows import StoredGroup
from flighty.geo import CONTINENT_NAMES, IATA_CODE_LENGTH, Airport, AirportIndex

ANYWHERE = "anywhere"
DEFAULT_GROUPS = [
    ("SoCal", "origin", "SAN, SNA, LAX, TIJ", 1.0),
    ("SoCal secondary", "origin", "ONT, BUR, LGB, PSP", 0.5),
    ("Pacific Northwest", "destination", "YVR, SEA, BLI", 3.0),
    ("Japan", "destination", "Japan", 3.0),
    ("Europe", "destination", "Europe", 2.0),
]


@dataclass(frozen=True)
class WatchGroup:
    id: int
    name: str
    role: str
    spec: str
    weight: float
    enabled: bool
    airports: tuple[str, ...]
    continents: tuple[str, ...]
    unresolved: tuple[str, ...]


@dataclass(frozen=True)
class Resolution:
    airports: tuple[str, ...]
    continents: tuple[str, ...]
    unresolved: tuple[str, ...]


def resolve_spec(index: AirportIndex, spec: str) -> Resolution:
    airports: list[str] = []
    continents: list[str] = []
    unresolved: list[str] = []
    for token in _tokens(spec):
        found, continent = _resolve_token(index, token)
        airports.extend(code for code in found if code not in airports)
        if continent:
            continents.append(continent)
        if not found:
            unresolved.append(token)
    return Resolution(tuple(airports), tuple(continents), tuple(unresolved))


def resolve_places(db: Database, index: AirportIndex, text: str) -> Resolution:
    """Resolves a text that can name stored groups as well as airports, cities and countries."""
    spec_of_group = {group.name.lower(): group.spec for group in _stored_groups(db)}
    spec = spec_of_group.get(text.strip().lower(), text)
    return resolve_spec(
        index, ", ".join(spec_of_group.get(token.lower(), token) for token in _tokens(spec))
    )


def load_groups(db: Database, index: AirportIndex, role: str | None = None) -> list[WatchGroup]:
    groups = [_resolved(index, group) for group in _stored_groups(db)]
    return [group for group in groups if role is None or group.role == role]


def enabled_airports(db: Database, index: AirportIndex, role: str) -> list[str]:
    groups = load_groups(db, index, role=role)
    return [code for group in groups if group.enabled for code in group.airports]


def seed_default_groups(db: Database) -> None:
    if db.scalar("SELECT COUNT(*) FROM watch_group"):
        return
    db.executemany(
        "INSERT INTO watch_group(name, role, spec, weight) VALUES (?, ?, ?, ?)", DEFAULT_GROUPS
    )


def _stored_groups(db: Database) -> list[StoredGroup]:
    return db.select(
        StoredGroup,
        f"SELECT {StoredGroup.columns()} FROM watch_group ORDER BY role DESC, weight DESC, name",
    )


def _resolved(index: AirportIndex, stored: StoredGroup) -> WatchGroup:
    resolution = resolve_spec(index, stored.spec)
    return WatchGroup(
        id=stored.id,
        name=stored.name,
        role=stored.role,
        spec=stored.spec,
        weight=stored.weight,
        enabled=bool(stored.enabled),
        airports=resolution.airports,
        continents=resolution.continents,
        unresolved=resolution.unresolved,
    )


def _tokens(spec: str) -> list[str]:
    return [token.strip() for token in spec.split(",") if token.strip()]


def _resolve_token(index: AirportIndex, token: str) -> tuple[list[str], str | None]:
    code = token.upper()
    if len(code) == IATA_CODE_LENGTH and code in index:
        return [code], None
    continent = _continent_code(token)
    if continent:
        return _major_codes(index, lambda airport: airport.continent == continent), continent
    lowered = token.lower()
    by_country = _major_codes(index, lambda airport: _is_country(airport, lowered))
    if by_country:
        return by_country, None
    return _major_codes(index, lambda airport: airport.city.lower() == lowered), None


def _continent_code(token: str) -> str | None:
    lowered = token.lower()
    for code, name in CONTINENT_NAMES.items():
        if lowered == name.lower():
            return code
    return None


def _is_country(airport: Airport, lowered: str) -> bool:
    return lowered in (airport.country.lower(), airport.country_code.lower())


def _major_codes(index: AirportIndex, matches: Callable[[Airport], bool]) -> list[str]:
    matching = [airport for airport in index.all() if matches(airport)]
    large = [airport.iata for airport in matching if airport.size == "large"]
    if large:
        return sorted(large)
    return sorted(airport.iata for airport in matching if airport.size == "medium")
