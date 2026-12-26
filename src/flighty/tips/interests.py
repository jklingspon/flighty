"""What a deal title means to the user: which of their origins and which destinations."""

import re
from dataclasses import dataclass

from flighty.analysis.traffic import busiest_for_one_search
from flighty.app import App
from flighty.db import Database
from flighty.geo import IATA_CODE_LENGTH
from flighty.geo.groups import enabled_airports
from flighty.tips.places import Places, folded
from flighty.tips.titles import Route, find_route, is_about_flights, is_mistake


@dataclass(frozen=True)
class Subject:
    """An empty origin means the deal leaves from somewhere else."""

    origin: str = ""
    destinations: tuple[str, ...] = ()


@dataclass(frozen=True)
class Interests:
    db: Database
    places: Places
    origin_keywords: list[str]
    wanted: frozenset[str]
    home: frozenset[str]

    def subject_of(self, title: str) -> Subject:
        route = find_route(title, self._names_place)
        if route is None:
            return self._subject_without_route(title)
        origin = match_origin(route.departure, self.origin_keywords)
        if origin or not route.both_ways:
            return Subject(origin, self._airports_in(route.arrival, from_home=bool(origin)))
        return self._subject_of_either_way(route)

    def _subject_of_either_way(self, route: Route) -> Subject:
        origin = match_origin(route.arrival, self.origin_keywords)
        ends = f"{route.departure}, {route.arrival}" if origin else route.arrival
        return Subject(origin, self._airports_in(ends, from_home=bool(origin)))

    def _subject_without_route(self, title: str) -> Subject:
        if not is_about_flights(title):
            return Subject()
        origin = match_origin(title, self.origin_keywords)
        named = self._airports_in(title, from_home=False) if origin or is_mistake(title) else ()
        return Subject(origin, named)

    def _names_place(self, text: str) -> bool:
        is_home = bool(match_origin(text, self.origin_keywords))
        return is_home or bool(self.places.airports_in(text))

    def _airports_in(self, text: str, from_home: bool) -> tuple[str, ...]:
        """From home any place counts. From elsewhere only the wanted ones do."""
        named = [code for code in self.places.airports_in(text) if code not in self.home]
        wanted = [code for code in named if code in self.wanted]
        airports = wanted or (named if from_home else [])
        return busiest_for_one_search(self.db, airports, "destination")


def load_interests(app: App) -> Interests:
    return Interests(
        db=app.db,
        places=Places(app.index),
        origin_keywords=origin_keywords(app),
        wanted=frozenset(enabled_airports(app.db, app.index, "destination")),
        home=frozenset(enabled_airports(app.db, app.index, "origin")),
    )


def origin_keywords(app: App) -> list[str]:
    keywords = [word.strip() for word in app.settings.get("tips.keywords").split(",")]
    for code in enabled_airports(app.db, app.index, "origin"):
        keywords += [code, app.index.get(code).city]
    return sorted({word for word in keywords if word}, key=len, reverse=True)


def match_origin(text: str, keywords: list[str]) -> str:
    return next((keyword for keyword in keywords if _names_origin(text, keyword)), "")


def _names_origin(text: str, keyword: str) -> bool:
    is_airport_code = len(keyword) == IATA_CODE_LENGTH and keyword.isupper()
    if is_airport_code:
        return bool(re.search(rf"\b{keyword}\b(?!\s[A-Z]{{4,}})", text))
    is_province_or_state = "(?<!, )"
    pattern = rf"{is_province_or_state}\b{re.escape(folded(keyword))}\b"
    return bool(re.search(pattern, folded(text)))
