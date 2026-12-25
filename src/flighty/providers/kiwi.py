"""Kiwi.com's public MCP server, which prices an area over a range of dates in one request."""

import json
from collections.abc import Iterator
from datetime import date, datetime
from http import HTTPStatus
from itertools import pairwise

import httpx

from flighty.clock import SECONDS_PER_MINUTE
from flighty.providers import (
    HORIZON_SOURCE,
    AreaRequest,
    JsonObject,
    ProviderBlockedError,
    ProviderError,
    Quote,
)
from flighty.trip import ECONOMY

SOURCE = HORIZON_SOURCE
SERVER_URL = "https://mcp.kiwi.com/"
HEADERS = {"Accept": "application/json, text/event-stream"}
BLOCKING_STATUS_CODES = {HTTPStatus.FORBIDDEN, HTTPStatus.TOO_MANY_REQUESTS}
TIMEOUT_S = 60
EVENT_DATA = "data: "
DATE_FORMAT = "%d/%m/%Y"
CLOCK_FORMAT = "%H:%M"
CABIN_CODES = {ECONOMY: "M", "premium_economy": "W", "business": "C", "first": "F"}


class Kiwi:
    name = SOURCE

    def __init__(self, currency: str = "USD") -> None:
        self._currency = currency

    def cheapest_dates(self, request: AreaRequest) -> list[Quote]:
        """The cheapest trip to each city of the area, or the cheapest trips to one airport."""
        call = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "search-flight", "arguments": self._arguments(request)},
        }
        return parse_reply(_post(call), request.cabin)

    def _arguments(self, request: AreaRequest) -> JsonObject:
        arguments = {
            "flyFrom": request.origin,
            "flyTo": request.area,
            "departureDate": _day_first(request.first_date),
            "departureDateTo": _day_first(request.last_date),
            "cabinClass": CABIN_CODES[request.cabin],
            "one_for_city": request.one_per_city,
            "max_sector_stopovers": request.max_stops,
            "allow_self_transfer": False,
            "currency": self._currency,
        }
        if request.nights:
            arguments["nights_in_dst_from"], arguments["nights_in_dst_to"] = request.nights
        return arguments


def parse_reply(body: str, cabin: str) -> list[Quote]:
    try:
        found = _search_result(body)["itineraries"]
        return [_quote(itinerary, cabin) for itinerary in found if _is_closed(itinerary)]
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
        raise ProviderError(f"kiwi sent an unreadable reply: {error!r}") from error


def _post(call: JsonObject) -> str:
    try:
        response = httpx.post(SERVER_URL, json=call, headers=HEADERS, timeout=TIMEOUT_S)
    except httpx.HTTPError as error:
        raise ProviderError(str(error)) from error
    if response.status_code in BLOCKING_STATUS_CODES:
        raise ProviderBlockedError(f"kiwi HTTP {response.status_code}")
    if response.status_code != HTTPStatus.OK:
        raise ProviderError(f"kiwi HTTP {response.status_code}")
    return response.text


def _search_result(body: str) -> JsonObject:
    """The search result inside the reply, which arrives as a stream of one event."""
    reply = json.loads(next(_event_data(body), body))
    failure = reply.get("error")
    if failure:
        raise ProviderError(f"kiwi: {failure['message']}")
    result = reply["result"]
    if result.get("isError"):
        raise ProviderError(f"kiwi: {result['content'][0]['text']}")
    found = result["structuredContent"]
    if found.get("error"):
        raise ProviderError(f"kiwi: {found['error']}")
    return found


def _event_data(body: str) -> Iterator[str]:
    return (
        line.removeprefix(EVENT_DATA) for line in body.splitlines() if line.startswith(EVENT_DATA)
    )


def _day_first(iso_date: str) -> str:
    return date.fromisoformat(iso_date).strftime(DATE_FORMAT)


def _is_closed(itinerary: JsonObject) -> bool:
    """False for a return from another airport, which a stored round trip cannot express."""
    outbound, inbound = itinerary["outbound"], itinerary.get("inbound")
    if inbound is None:
        return True
    return (inbound["from"], inbound["to"]) == (outbound["to"], outbound["from"])


def _quote(itinerary: JsonObject, cabin: str) -> Quote:
    outbound, inbound = itinerary["outbound"], itinerary.get("inbound")
    segments = outbound["segments"]
    t_depart = datetime.fromisoformat(outbound["departureTime"])
    return Quote(
        origin=outbound["from"],
        destination=outbound["to"],
        depart_date=t_depart.date().isoformat(),
        return_date=_departure_date(inbound) if inbound else "",
        price=float(itinerary["price"]),
        stops=outbound["stops"],
        carrier=segments[0]["carrier"],
        duration_min=outbound["durationSeconds"] // SECONDS_PER_MINUTE,
        via=",".join(_layovers(segments)),
        source=SOURCE,
        cabin=cabin,
        t_depart=t_depart.strftime(CLOCK_FORMAT),
        flight_numbers=" ".join(segment["flightNumber"] for segment in segments),
        link=itinerary["bookingUrl"],
    )


def _departure_date(leg: JsonObject) -> str:
    return datetime.fromisoformat(leg["departureTime"]).date().isoformat()


def _layovers(segments: list[JsonObject]) -> list[str]:
    return [
        f"{arriving['to']}:{_minutes_between(arriving, departing)}"
        for arriving, departing in pairwise(segments)
    ]


def _minutes_between(arriving: JsonObject, departing: JsonObject) -> int:
    t_arrive = datetime.fromisoformat(arriving["arrivalTime"])
    t_depart = datetime.fromisoformat(departing["departureTime"])
    return int((t_depart - t_arrive).total_seconds() // SECONDS_PER_MINUTE)
