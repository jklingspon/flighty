"""Fare data sources behind one interface."""

from dataclasses import dataclass, field
from typing import Any

from flighty.bags import price_with_bag
from flighty.trip import ECONOMY, ONE_WAY, ROUND_TRIP, Trip, kind_of

LIVE_SOURCE = "google"
HORIZON_SOURCE = "kiwi"
JsonObject = dict[str, Any]
MINUTES_PER_HOUR = 60
EXPLORE_LABEL_ENDING = 2


class ProviderError(Exception):
    """A provider call failed for this request only."""


class ProviderBlockedError(ProviderError):
    """The provider is refusing requests and the caller should back off."""


@dataclass(frozen=True)
class Quote:
    origin: str
    destination: str
    depart_date: str
    return_date: str
    price: float
    stops: int | None
    carrier: str | None
    duration_min: int | None
    via: str
    source: str
    cabin: str = ECONOMY
    t_depart: str = ""
    flight_numbers: str = ""
    link: str = ""

    @property
    def kind(self) -> str:
        return kind_of(self.return_date)

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.origin, self.destination, self.depart_date, self.return_date)

    @property
    def route(self) -> tuple[str, str, str]:
        return (self.origin, self.destination, self.kind)

    @property
    def trip(self) -> Trip:
        return Trip(self.origin, self.destination, self.depart_date, self.return_date, self.cabin)


@dataclass(frozen=True)
class PriceInsight:
    """Google's view of one searched trip: its price, typical range and daily history."""

    current_price: float
    typical_low: float
    typical_high: float
    history: tuple[tuple[int, float], ...]


@dataclass(frozen=True)
class HiddenCityQuote:
    origin: str
    hidden_destination: str
    ticketed_destination: str
    depart_date: str
    price: float
    direct_price: float
    carrier: str | None
    via: str


@dataclass(frozen=True)
class Findings:
    quotes: list[Quote]
    hidden: list[HiddenCityQuote]
    insight: PriceInsight | None = None
    flights: list[Quote] = field(default_factory=list)


@dataclass(frozen=True)
class ExploreRequest:
    origin: str
    region: str
    depart_date: str
    max_stops: int = 2
    cabin: str = ECONOMY

    @property
    def label(self) -> str:
        return f"{self.origin}>{self.region} {self.depart_date} ow {self.cabin}"


@dataclass(frozen=True)
class AreaRequest:
    """Asks for the cheapest dates to an airport, a country or a continent within a period."""

    origin: str
    area: str
    first_date: str
    last_date: str
    nights: tuple[int, int] | None = None
    max_stops: int = 2
    cabin: str = ECONOMY
    area_name: str = ""
    per_city: bool = True

    @property
    def one_per_city(self) -> bool:
        """Kiwi answers a premium search with one result per city with nothing at all."""
        return self.per_city and self.cabin == ECONOMY

    @property
    def label(self) -> str:
        kind = ROUND_TRIP if self.nights else ONE_WAY
        name = area_label(self.area_name or self.area)
        return f"{self.origin}>{name} {self.first_date} {kind} {self.cabin}"


@dataclass(frozen=True)
class SearchRequest:
    origins: tuple[str, ...]
    destinations: tuple[str, ...]
    depart_date: str
    return_date: str = ""
    max_stops: int = 2
    layover_airports: tuple[str, ...] = ()
    cabin: str = ECONOMY

    @property
    def label(self) -> str:
        dates = f"{self.depart_date}/{self.return_date}" if self.return_date else self.depart_date
        return f"{'+'.join(self.origins)}>{'+'.join(self.destinations)} {dates}"


@dataclass(frozen=True)
class ProbedShape:
    """What a probe's label says was asked. The target of a sweep can be a region or a country."""

    origins: tuple[str, ...]
    targets: tuple[str, ...]
    depart_date: str
    return_date: str
    cabin: str

    @property
    def route(self) -> str:
        return f"{'+'.join(self.origins)}>{'+'.join(self.targets)}"


def probed_shape(label: str) -> ProbedShape:
    """Reads back the label of any request."""
    route, dates, *kind_and_cabin = label.split(" ")
    origins, targets = (tuple(side.split("+")) for side in route.split(">"))
    depart_date, _, return_date = dates.partition("/")
    names_cabin = len(kind_and_cabin) == EXPLORE_LABEL_ENDING
    cabin = kind_and_cabin[-1] if names_cabin else ECONOMY
    return ProbedShape(origins, targets, depart_date, return_date, cabin)


def area_label(name: str) -> str:
    """The name without its spaces, which separate the parts of a label."""
    return name.replace(" ", "-")


def cheapest(quotes: list[Quote]) -> Quote | None:
    """The quote that costs least with a carry-on bag."""
    return min(quotes, key=price_with_bag, default=None)


def cheapest_only(quotes: list[Quote]) -> list[Quote]:
    """A multi-airport search lists the best options overall, so only its minimum is reliable."""
    return [min(quotes, key=price_with_bag)] if quotes else []


def describe_layovers(via: str) -> str:
    """Turns the stored form 'LIS:130,MAD' into 'LIS 2h 10m, MAD'."""
    return ", ".join(_describe_layover(stop) for stop in via.split(",") if stop)


def _describe_layover(stop: str) -> str:
    airport, _, minutes = stop.partition(":")
    if not minutes:
        return airport
    hours, rest = divmod(int(minutes), MINUTES_PER_HOUR)
    return f"{airport} {hours}h {rest:02d}m"
