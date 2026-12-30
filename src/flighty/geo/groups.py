"""Watch groups: named sets of airports given as codes, cities, regions, countries or continents."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from flighty.db import Database
from flighty.db.rows import StoredGroup
from flighty.geo import CONTINENT_NAMES, IATA_CODE_LENGTH, Airport, AirportIndex
from flighty.geo.names import city_names, has_words, plain, usual_name

ANYWHERE = "anywhere"
CONTINENT_CODES = {name.lower(): code for code, name in CONTINENT_NAMES.items()}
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
    """The places of a spec. Areas are its countries and continents, loose codes the rest."""

    airports: tuple[str, ...]
    continents: tuple[str, ...]
    unresolved: tuple[str, ...]
    areas: tuple[str, ...]
    loose_codes: tuple[str, ...]


@dataclass(frozen=True)
class Place:
    """The airports of one name, with its area when it is a whole country or continent."""

    airports: list[str]
    continent: str = ""
    area: str = ""


def resolve_spec(index: AirportIndex, spec: str) -> Resolution:
    places = {token: _find_place(index, token) for token in _tokens(spec)}
    found = places.values()
    return Resolution(
        airports=_distinct(code for place in found for code in place.airports),
        continents=_distinct(place.continent for place in found if place.continent),
        unresolved=tuple(token for token, place in places.items() if not place.airports),
        areas=_distinct(place.area for place in found if place.area),
        loose_codes=_distinct(code for place in found if not place.area for code in place.airports),
    )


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


def _distinct(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


def _find_place(index: AirportIndex, token: str) -> Place:
    code = token.upper()
    if len(code) == IATA_CODE_LENGTH and code in index:
        return Place([code])
    name = usual_name(token)
    continent = CONTINENT_CODES.get(name)
    if continent:
        inside = _major_codes(index, lambda airport: airport.continent == continent)
        return Place(inside, continent, CONTINENT_NAMES[continent])
    in_country = _major_codes(index, lambda airport: _is_country(airport, name))
    if in_country:
        return Place(in_country, area=index.get(in_country[0]).country_code)
    return Place(_named_within_a_country(index, name))


def _is_country(airport: Airport, name: str) -> bool:
    return name in (plain(airport.country), airport.country_code.lower())


def _named_within_a_country(index: AirportIndex, name: str) -> list[str]:
    """The airports of a city, else of a state or province, else those with the name in theirs."""
    return (
        _major_codes(index, lambda airport: name in city_names(airport.city))
        or _major_codes(index, lambda airport: name == plain(airport.region))
        or _major_codes(index, lambda airport: has_words(airport.name, name))
    )


def _major_codes(index: AirportIndex, matches: Callable[[Airport], bool]) -> list[str]:
    matching = [airport for airport in index.all() if matches(airport)]
    large = [airport.iata for airport in matching if airport.size == "large"]
    if large:
        return sorted(large)
    return sorted(airport.iata for airport in matching if airport.size == "medium")
