"""The origins and destinations the user cares about, as words to look for in a deal title."""

import re
from dataclasses import dataclass

from flighty.analysis.traffic import busiest_first
from flighty.app import App
from flighty.geo import IATA_CODE_LENGTH
from flighty.geo.groups import enabled_airports
from flighty.providers.google import MAX_AIRPORTS_PER_SIDE

MISTAKE_PATTERN = re.compile(
    r"\b(?:mistake|error|glitch)\s*(?:fare|price)|mispric|fat.finger", re.IGNORECASE
)
GONE_PATTERN = re.compile(r"\b(?:deal gone|expired|no longer available)\b", re.IGNORECASE)
ROUTE_SEPARATOR = " to "


@dataclass(frozen=True)
class Interests:
    origin_keywords: list[str]
    destination_airports: dict[str, tuple[str, ...]]

    def origin_in(self, title: str) -> str:
        return match_origin(title, self.origin_keywords)

    def destinations_in(self, title: str) -> tuple[str, ...]:
        """Airports of interest named after the title's "to", by city or country."""
        arrival_text = title.split(ROUTE_SEPARATOR, 1)[-1]
        found: list[str] = []
        for place in self._place_pattern.findall(arrival_text):
            found += [code for code in self.destination_airports[place] if code not in found]
        return tuple(found[:MAX_AIRPORTS_PER_SIDE])

    @property
    def _place_pattern(self) -> re.Pattern:
        longest_first = sorted(self.destination_airports, key=len, reverse=True)
        names = "|".join(re.escape(place) for place in longest_first)
        return re.compile(rf"\b(?:{names})\b") if names else re.compile(r"(?!)")


def load_interests(app: App) -> Interests:
    return Interests(origin_keywords(app), _destination_airports(app))


def is_mistake(text: str) -> bool:
    return bool(MISTAKE_PATTERN.search(text))


def is_gone(text: str) -> bool:
    return bool(GONE_PATTERN.search(text))


def origin_keywords(app: App) -> list[str]:
    keywords = [word.strip() for word in app.settings.get("tips.keywords").split(",")]
    for code in enabled_airports(app.db, app.index, "origin"):
        keywords += [code, app.index.get(code).city]
    return sorted({word for word in keywords if word}, key=len, reverse=True)


def match_origin(title: str, keywords: list[str]) -> str:
    for keyword in keywords:
        if re.search(rf"\b{re.escape(keyword)}\b", title, flags=_case_flags(keyword)):
            return keyword
    return ""


def _case_flags(keyword: str) -> int:
    is_airport_code = len(keyword) == IATA_CODE_LENGTH and keyword.isupper()
    return 0 if is_airport_code else re.IGNORECASE


def _destination_airports(app: App) -> dict[str, tuple[str, ...]]:
    """A country name maps to its busiest airports first, which are its main gateways."""
    wanted = set(enabled_airports(app.db, app.index, "destination"))
    by_place: dict[str, list[str]] = {}
    for code in busiest_first(app.db, wanted, "destination"):
        airport = app.index.get(code)
        for place in (airport.city, airport.country):
            by_place.setdefault(place, []).append(code)
    return {place: tuple(codes) for place, codes in by_place.items() if place}
