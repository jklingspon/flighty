"""The cities, countries and regions that a deal title can name."""

import re
import unicodedata
from collections.abc import Iterable

from flighty.geo import CONTINENT_NAMES, Airport, AirportIndex

PRICED_SIZES = ("large", "medium")
EVERYDAY_WORDS = frozenset({"fare", "page"})
NOT_AIRPORT_CODES = frozenset({"USA", "USD", "CAD", "AUD", "EUR", "GBP", "NEW", "FOR", "THE"})
CODE_PATTERN = re.compile(r"\b[A-Z]{3}\b(?!\s[A-Z]{4,})")
OTHER_CITY_NAMES = {
    "bali": ("DPS",),
    "cebu": ("CEB",),
    "dallas": ("DFW", "DAL"),
    "denpasar": ("DPS",),
    "gothenburg": ("GOT",),
    "kona": ("KOA",),
    "macao": ("MFM",),
    "maui": ("OGG",),
    "new mexico": ("ABQ",),
    "new york": ("JFK", "EWR", "LGA"),
    "rio": ("GIG", "SDU"),
    "washington": ("IAD", "DCA", "BWI"),
}
CITY_CODES = {
    "BJS": ("PEK", "PKX"),
    "CHI": ("ORD", "MDW"),
    "LON": ("LHR", "LGW", "STN", "LTN"),
    "MIL": ("MXP", "LIN", "BGY"),
    "NYC": ("JFK", "EWR", "LGA"),
    "OSA": ("KIX", "ITM"),
    "PAR": ("CDG", "ORY"),
    "RIO": ("GIG", "SDU"),
    "ROM": ("FCO", "CIA"),
    "SAO": ("GRU", "CGH", "VCP"),
    "SEL": ("ICN", "GMP"),
    "TYO": ("NRT", "HND"),
    "WAS": ("IAD", "DCA", "BWI"),
    "YMQ": ("YUL",),
    "YTO": ("YYZ", "YTZ"),
}
OTHER_COUNTRY_NAMES = {"usa": "US", "uk": "GB", "uae": "AE", "korea": "KR", "czechia": "CZ"}
REGION_COUNTRIES = {
    "scandinavia": ("DK", "NO", "SE"),
    "southeast asia": ("ID", "KH", "LA", "MY", "PH", "SG", "TH", "VN"),
}
HAWAII = ("HNL", "OGG", "KOA", "LIH")


class Places:
    """Finds the airports of the places named in a text, whatever its case and accents."""

    def __init__(self, index: AirportIndex) -> None:
        self._index = index
        self._cities: dict[str, list[str]] = {}
        self._countries: dict[str, list[str]] = {}
        self._regions: dict[str, list[str]] = {}
        for airport in index.all():
            if airport.size in PRICED_SIZES:
                self._add(airport)
        self._add_other_names()
        self._city_pattern = _any_of(self._cities)
        self._country_pattern = _any_of(self._countries)
        self._region_pattern = _any_of(self._regions)

    def airports_in(self, text: str) -> list[str]:
        """Those of the cities named, else of the codes, else of the country or the region."""
        plain = folded(text)
        in_country = _listed(self._countries, self._country_pattern, plain)
        cities = _listed(self._cities, self._city_pattern, plain)
        if cities:
            return [code for code in cities if code in in_country] or cities
        in_region = _listed(self._regions, self._region_pattern, plain)
        return self._coded_in(text) or in_country or in_region

    def _coded_in(self, text: str) -> list[str]:
        found: list[str] = []
        for code in CODE_PATTERN.findall(text):
            if code in NOT_AIRPORT_CODES:
                continue
            found += CITY_CODES.get(code, (code,) if code in self._index else ())
        return found

    def _add(self, airport: Airport) -> None:
        for name in _spellings(airport.city):
            _append(self._cities, name, airport.iata)
        if airport.size != "large":
            return
        _append(self._countries, folded(airport.country), airport.iata)
        _append(self._regions, CONTINENT_NAMES[airport.continent].lower(), airport.iata)
        for region, countries in REGION_COUNTRIES.items():
            if airport.country_code in countries:
                _append(self._regions, region, airport.iata)

    def _add_other_names(self) -> None:
        for name, codes in OTHER_CITY_NAMES.items():
            known = [code for code in codes if code in self._index]
            if known:
                self._cities[name] = known
        self._regions["hawaii"] = [code for code in HAWAII if code in self._index]
        large = [airport for airport in self._index.all() if airport.size == "large"]
        for name, country_code in OTHER_COUNTRY_NAMES.items():
            for airport in large:
                if airport.country_code == country_code:
                    _append(self._countries, name, airport.iata)


def folded(text: str) -> str:
    """Lower case without accents, so that Reykjavik and REYKJAVÍK are one name."""
    letters = unicodedata.normalize("NFKD", text.replace("\N{RIGHT SINGLE QUOTATION MARK}", "'"))
    plain = "".join(letter for letter in letters if not unicodedata.combining(letter)).lower()
    return re.sub(r"\bsouth[ -]east\b", "southeast", plain)


def _spellings(city: str) -> list[str]:
    without_note = re.sub(r"\(.*?\)", "", folded(city))
    names = [name.strip() for name in without_note.split("/")]
    return [name for name in names if name and name not in EVERYDAY_WORDS]


def _append(airports: dict[str, list[str]], name: str, code: str) -> None:
    if name:
        airports.setdefault(name, []).append(code)


def _any_of(names: Iterable[str]) -> re.Pattern:
    longest_first = sorted(names, key=len, reverse=True)
    alternatives = "|".join(re.escape(name) for name in longest_first)
    return re.compile(rf"\b(?:{alternatives})\b") if alternatives else re.compile(r"(?!)")


def _listed(airports: dict[str, list[str]], pattern: re.Pattern, text: str) -> list[str]:
    found = [code for name in pattern.findall(text) for code in airports[name]]
    return list(dict.fromkeys(found))
