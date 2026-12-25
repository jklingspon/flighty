import json
from datetime import date

import httpx
import pytest

from flighty.providers import AreaRequest, ProviderBlockedError, ProviderError
from flighty.providers.kiwi import SERVER_URL, Kiwi, parse_reply

JAPAN = AreaRequest("LAX", "JP", "2027-01-05", "2027-11-20", area_name="Japan")
TOKYO_AND_BACK = AreaRequest("LAX", "NRT", "2027-01-05", "2027-11-20", nights=(1, 60))
BOOKING_URL = "https://kiwi.com/u/example"


def segment(start: str, end: str, t_depart: str, t_arrive: str, flight: str) -> dict:
    return {
        "from": start,
        "to": end,
        "departureTime": t_depart,
        "arrivalTime": t_arrive,
        "carrier": flight[:2],
        "flightNumber": flight,
    }


def leg(*segments: dict, duration_s: int = 42300) -> dict:
    return {
        "from": segments[0]["from"],
        "to": segments[-1]["to"],
        "departureTime": segments[0]["departureTime"],
        "durationSeconds": duration_s,
        "stops": len(segments) - 1,
        "segments": list(segments),
    }


VIA_MANILA = leg(
    segment("LAX", "MNL", "2027-03-30T23:30:00", "2027-04-01T05:00:00", "PR103"),
    segment("MNL", "KIX", "2027-04-01T07:10:00", "2027-04-01T12:05:00", "PR412"),
)
TO_NARITA = leg(segment("LAX", "NRT", "2027-01-26T09:40:00", "2027-01-27T14:25:00", "ZG23"))
FROM_NARITA = leg(segment("NRT", "LAX", "2027-02-10T14:45:00", "2027-02-10T07:50:00", "ZG24"))
FROM_HANEDA = leg(segment("HND", "LAX", "2027-02-10T21:25:00", "2027-02-10T15:00:00", "NH106"))


def itinerary(price: float, outbound: dict, inbound: dict | None = None) -> dict:
    found = {"price": price, "bookingUrl": BOOKING_URL, "outbound": outbound}
    return found | ({"inbound": inbound} if inbound else {})


def event_with(message: dict) -> str:
    return f"event: message\r\ndata: {json.dumps(message)}\r\n\r\n"


def reply_with(*itineraries: dict, error: str | None = None) -> str:
    found = {"currency": "USD", "itineraries": list(itineraries), "error": error}
    return event_with({"jsonrpc": "2.0", "id": 1, "result": {"structuredContent": found}})


class Server:
    """Stands in for httpx.post and keeps the call it was sent."""

    def __init__(self, status_code: int, body: str) -> None:
        self._status_code = status_code
        self._body = body
        self.address = ""
        self.arguments = {}

    def __call__(self, address: str, json: dict, **options) -> httpx.Response:
        self.address = address
        self.arguments = json["params"]["arguments"]
        return httpx.Response(self._status_code, text=self._body)


def answering(monkeypatch, status_code: int = 200, body: str = "") -> Server:
    server = Server(status_code, body)
    monkeypatch.setattr(httpx, "post", server)
    return server


def test_a_one_way_carries_its_flights_layovers_and_booking_link():
    (quote,) = parse_reply(reply_with(itinerary(441.0, VIA_MANILA)), "economy")
    assert quote.key == ("LAX", "KIX", "2027-03-30", "")
    assert (quote.price, quote.stops, quote.carrier) == (441.0, 1, "PR")
    assert (quote.via, quote.flight_numbers) == ("MNL:130", "PR103 PR412")
    assert (quote.t_depart, quote.duration_min) == ("23:30", 705)
    assert (quote.source, quote.link) == ("kiwi", BOOKING_URL)


def test_a_round_trip_takes_its_return_date_from_the_way_back():
    (quote,) = parse_reply(reply_with(itinerary(706.0, TO_NARITA, FROM_NARITA)), "business")
    assert quote.key == ("LAX", "NRT", "2027-01-26", "2027-02-10")
    assert (quote.flight_numbers, quote.cabin) == ("ZG23", "business")


def test_a_return_from_another_airport_is_left_out():
    open_jaw = itinerary(650.0, TO_NARITA, FROM_HANEDA)
    assert parse_reply(reply_with(open_jaw), "economy") == []


def test_a_country_is_asked_for_the_cheapest_trip_per_city_on_joined_tickets(monkeypatch):
    server = answering(monkeypatch, body=reply_with())
    assert Kiwi("EUR").cheapest_dates(JAPAN) == []
    assert server.address == SERVER_URL
    assert server.arguments == {
        "flyFrom": "LAX",
        "flyTo": "JP",
        "departureDate": "05/01/2027",
        "departureDateTo": "20/11/2027",
        "cabinClass": "M",
        "one_for_city": True,
        "max_sector_stopovers": 2,
        "allow_self_transfer": False,
        "currency": "EUR",
    }


def test_a_round_trip_request_names_the_shortest_and_longest_stay(monkeypatch):
    server = answering(monkeypatch, body=reply_with())
    Kiwi().cheapest_dates(TOKYO_AND_BACK)
    stay = (server.arguments["nights_in_dst_from"], server.arguments["nights_in_dst_to"])
    assert stay == (1, 60)


def test_a_business_request_asks_for_every_date_of_one_airport(monkeypatch):
    server = answering(monkeypatch, body=reply_with())
    Kiwi().cheapest_dates(AreaRequest("LAX", "NRT", "2027-01-05", "2027-11-20", cabin="business"))
    assert (server.arguments["cabinClass"], server.arguments["one_for_city"]) == ("C", False)


@pytest.mark.parametrize("status_code", [403, 429])
def test_a_refusal_is_a_block(monkeypatch, status_code):
    answering(monkeypatch, status_code)
    with pytest.raises(ProviderBlockedError, match=str(status_code)):
        Kiwi().cheapest_dates(JAPAN)


def test_a_server_error_and_a_lost_connection_are_plain_failures(monkeypatch):
    def disconnect(*arguments, **options):
        raise httpx.ConnectError("connection lost")

    answering(monkeypatch, 502)
    with pytest.raises(ProviderError, match="502"):
        Kiwi().cheapest_dates(JAPAN)
    monkeypatch.setattr(httpx, "post", disconnect)
    with pytest.raises(ProviderError, match="connection lost"):
        Kiwi().cheapest_dates(JAPAN)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (event_with({"error": {"code": -32000, "message": "too many calls"}}), "too many calls"),
        (
            event_with({"result": {"isError": True, "content": [{"text": "bad date"}]}}),
            "bad date",
        ),
        (reply_with(error="search failed"), "search failed"),
        ("<html>maintenance</html>", "unreadable"),
        (event_with({"result": {"structuredContent": {"itineraries": [{}]}}}), "unreadable"),
    ],
)
def test_a_reply_without_a_search_result_is_a_failure(body, message):
    with pytest.raises(ProviderError, match=message):
        parse_reply(body, "economy")


def test_the_label_names_the_area_the_trip_type_and_the_cabin():
    korea = AreaRequest("LAX", "KR", "2027-01-05", "2027-11-20", (1, 60), area_name="South Korea")
    assert JAPAN.label == "LAX>Japan 2027-01-05 ow economy"
    assert korea.label == "LAX>South-Korea 2027-01-05 rt economy"
    assert date.fromisoformat(korea.label.split(" ")[1]) == date(2027, 1, 5)
