"""Skiplagged's site endpoints: fares to anywhere and hidden-city itineraries."""

from dataclasses import dataclass
from datetime import datetime
from http import HTTPStatus
from itertools import pairwise

from curl_cffi import requests

from flighty.clock import SECONDS_PER_MINUTE
from flighty.providers import (
    Findings,
    HiddenCityQuote,
    JsonObject,
    ProviderBlockedError,
    ProviderError,
    Quote,
)

SOURCE = "skiplagged"
BASE_URL = "https://skiplagged.com/api"
BLOCKING_STATUS_CODES = {HTTPStatus.FORBIDDEN, HTTPStatus.TOO_MANY_REQUESTS}
TIMEOUT_S = 40
CENTS = 100
CLOCK_FORMAT = "%H:%M"
PASSENGERS = {"counts[adults]": 1, "counts[children]": 0}


@dataclass(frozen=True)
class Offer:
    """One priced itinerary of a search, with the airports it passes through."""

    path: list[str]
    price: float
    carrier: str | None
    duration_min: int | None
    layovers: str
    t_depart: str
    flight_numbers: str


class Skiplagged:
    name = SOURCE

    def anywhere(self, origin: str, depart_date: str) -> Findings:
        params = {"from": origin, "depart": depart_date, "return": "", "format": "v2"}
        return parse_anywhere(self._get("skipsy.php", params), origin, depart_date)

    def search(self, origin: str, destination: str, depart_date: str) -> Findings:
        params = {
            "from": origin,
            "to": destination,
            "depart": depart_date,
            "return": "",
            "format": "v3",
        }
        return parse_search(self._get("search.php", params), destination, depart_date)

    def _get(self, endpoint: str, params: dict[str, str]) -> JsonObject:
        query = {**params, **PASSENGERS}
        try:
            response = requests.get(
                f"{BASE_URL}/{endpoint}", params=query, impersonate="chrome", timeout=TIMEOUT_S
            )
        except requests.RequestsError as error:
            raise ProviderError(str(error)) from error
        if response.status_code in BLOCKING_STATUS_CODES:
            raise ProviderBlockedError(f"skiplagged HTTP {response.status_code}")
        if response.status_code != HTTPStatus.OK:
            raise ProviderError(f"skiplagged HTTP {response.status_code}")
        return _json(response)


def parse_anywhere(payload: JsonObject, origin: str, depart_date: str) -> Findings:
    quotes = []
    hidden = []
    for trip in payload.get("trips", []):
        if trip.get("hidden_city"):
            hidden.append(_anywhere_hidden(trip, origin, depart_date))
        else:
            quotes.append(_anywhere_quote(trip, origin, depart_date))
    return Findings(quotes, hidden)


def parse_search(payload: JsonObject, destination: str, depart_date: str) -> Findings:
    arrival_airports = _arrival_airports(payload, destination)
    offers = _offers(payload)
    direct = [offer for offer in offers if offer.path[-1] in arrival_airports]
    quotes = [_search_quote(offer, depart_date) for offer in direct]
    direct_price = min((quote.price for quote in quotes), default=None)
    if not direct_price:
        return Findings(quotes, [])
    hidden = [
        _search_hidden(offer, depart_date, direct_price, arrival_airports)
        for offer in offers
        if _passes_through(offer.path, arrival_airports)
    ]
    return Findings(quotes, hidden)


def _offers(payload: JsonObject) -> list[Offer]:
    flights = payload.get("flights", {})
    listed = payload.get("itineraries", {}).get("outbound", [])
    return [
        _offer(itinerary, flights[itinerary["flight"]])
        for itinerary in listed
        if itinerary.get("flight") in flights
    ]


def _offer(itinerary: JsonObject, flight: JsonObject) -> Offer:
    segments = flight["segments"]
    return Offer(
        path=_path(flight),
        price=itinerary["one_way_price"] / CENTS,
        carrier=segments[0].get("airline"),
        duration_min=int(flight.get("duration", 0) / SECONDS_PER_MINUTE) or None,
        layovers=",".join(_layover(*stop) for stop in pairwise(segments)),
        t_depart=_moment(segments[0], "departure").strftime(CLOCK_FORMAT),
        flight_numbers=" ".join(f"{leg['airline']}{leg['flight_number']}" for leg in segments),
    )


def _layover(arriving: JsonObject, departing: JsonObject) -> str:
    waiting = _moment(departing, "departure") - _moment(arriving, "arrival")
    return f"{arriving['arrival']['airport']}:{int(waiting.total_seconds() // SECONDS_PER_MINUTE)}"


def _moment(segment: JsonObject, end: str) -> datetime:
    return datetime.fromisoformat(segment[end]["time"])


def _json(response: requests.Response) -> JsonObject:
    try:
        return response.json()
    except ValueError as error:
        raise ProviderError("skiplagged returned a non-JSON body") from error


def _anywhere_quote(trip: JsonObject, origin: str, depart_date: str) -> Quote:
    return Quote(
        origin=origin,
        destination=trip["city"],
        depart_date=depart_date,
        return_date="",
        price=trip["cost"] / CENTS,
        stops=None,
        carrier=None,
        duration_min=None,
        via="",
        source=SOURCE,
    )


def _anywhere_hidden(trip: JsonObject, origin: str, depart_date: str) -> HiddenCityQuote:
    return HiddenCityQuote(
        origin=origin,
        hidden_destination=trip["city"],
        ticketed_destination="",
        depart_date=depart_date,
        price=trip["cost"] / CENTS,
        direct_price=trip.get("regular_cost", trip["cost"]) / CENTS,
        carrier=None,
        via="",
    )


def _arrival_airports(payload: JsonObject, destination: str) -> set[str]:
    listed = payload.get("info", {}).get("to", {}).get("airports", [])
    return set(listed) | {destination}


def _path(flight: JsonObject) -> list[str]:
    segments = flight["segments"]
    arrivals = [segment["arrival"]["airport"] for segment in segments]
    return [segments[0]["departure"]["airport"], *arrivals]


def _passes_through(path: list[str], arrival_airports: set[str]) -> bool:
    return any(stop in arrival_airports for stop in path[1:-1])


def _first_layover_in(path: list[str], arrival_airports: set[str]) -> int:
    layovers = range(1, len(path) - 1)
    return next(position for position in layovers if path[position] in arrival_airports)


def _search_quote(offer: Offer, depart_date: str) -> Quote:
    return Quote(
        origin=offer.path[0],
        destination=offer.path[-1],
        depart_date=depart_date,
        return_date="",
        price=offer.price,
        stops=len(offer.path) - 2,
        carrier=offer.carrier,
        duration_min=offer.duration_min,
        via=offer.layovers,
        source=SOURCE,
        t_depart=offer.t_depart,
        flight_numbers=offer.flight_numbers,
    )


def _search_hidden(
    offer: Offer, depart_date: str, direct_price: float, arrival_airports: set[str]
) -> HiddenCityQuote:
    exit_position = _first_layover_in(offer.path, arrival_airports)
    return HiddenCityQuote(
        origin=offer.path[0],
        hidden_destination=offer.path[exit_position],
        ticketed_destination=offer.path[-1],
        depart_date=depart_date,
        price=offer.price,
        direct_price=direct_price,
        carrier=offer.carrier,
        via=",".join(offer.path[1:exit_position]),
    )
