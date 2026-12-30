from dataclasses import dataclass

import pytest
from curl_cffi import requests

from flighty.providers import ProviderBlockedError, ProviderError
from flighty.providers import skiplagged as skiplagged_module
from flighty.providers.skiplagged import BASE_URL, Skiplagged, parse_anywhere, parse_search

DAY = "2099-03-01"
ANYWHERE = {"trips": [{"city": "LAS", "cost": 1900}]}


def segment(airline: str, origin: str, destination: str, first_hour: int) -> dict:
    """A flight of two hours that leaves on the hour."""
    leaves, lands = (f"{DAY}T{hour:02}:00:00-08:00" for hour in (first_hour, first_hour + 2))
    return {
        "airline": airline,
        "flight_number": 7,
        "departure": {"airport": origin, "time": leaves},
        "arrival": {"airport": destination, "time": lands},
    }


NONSTOP = {"segments": [segment("AS", "SAN", "SEA", 8)], "duration": 10800}
VIA_SEATTLE = {"segments": [segment("AS", "SAN", "SEA", 8), segment("AS", "SEA", "PDX", 11)]}
SEARCH = {
    "flights": {"nonstop": NONSTOP},
    "itineraries": {"outbound": [{"flight": "nonstop", "one_way_price": 12000}]},
}


@dataclass
class Answer:
    status_code: int = 200
    payload: dict | None = None

    def json(self) -> dict:
        if self.payload is None:
            raise ValueError("the body is no JSON")
        return self.payload


class Site:
    """Stands in for the request function and keeps what it was asked."""

    def __init__(self, answer: Answer) -> None:
        self.answer = answer
        self.address = ""
        self.params = {}
        self.options = {}

    def __call__(self, address: str, params: dict, **options) -> Answer:
        self.address = address
        self.params = params
        self.options = options
        return self.answer


def answering(monkeypatch, answer: Answer) -> Site:
    site = Site(answer)
    monkeypatch.setattr(skiplagged_module.requests, "get", site)
    return site


def test_anywhere_asks_for_one_adult_from_the_origin(monkeypatch):
    site = answering(monkeypatch, Answer(payload=ANYWHERE))
    findings = Skiplagged().anywhere("SAN", DAY)
    assert site.address == f"{BASE_URL}/skipsy.php"
    assert (site.params["from"], site.params["depart"], site.params["format"]) == ("SAN", DAY, "v2")
    assert (site.params["counts[adults]"], site.params["counts[children]"]) == (1, 0)
    assert site.options["impersonate"] == "chrome"
    assert [(quote.destination, quote.price) for quote in findings.quotes] == [("LAS", 19.0)]


def test_a_search_asks_for_the_route_and_reads_its_itineraries(monkeypatch):
    site = answering(monkeypatch, Answer(payload=SEARCH))
    (quote,) = Skiplagged().search("SAN", "SEA", DAY).quotes
    assert site.address == f"{BASE_URL}/search.php"
    assert (site.params["from"], site.params["to"], site.params["format"]) == ("SAN", "SEA", "v3")
    assert (quote.origin, quote.destination, quote.price) == ("SAN", "SEA", 120.0)
    assert (quote.stops, quote.carrier, quote.duration_min) == (0, "AS", 180)


@pytest.mark.parametrize("status_code", [403, 429])
def test_a_refusal_asks_the_caller_to_back_off(monkeypatch, status_code):
    answering(monkeypatch, Answer(status_code))
    with pytest.raises(ProviderBlockedError, match=f"skiplagged HTTP {status_code}"):
        Skiplagged().anywhere("SAN", DAY)


def test_another_http_error_fails_this_request_only(monkeypatch):
    answering(monkeypatch, Answer(502))
    with pytest.raises(ProviderError, match="skiplagged HTTP 502") as raised:
        Skiplagged().search("SAN", "SEA", DAY)
    assert not isinstance(raised.value, ProviderBlockedError)


def test_a_body_that_is_no_json_is_a_provider_error(monkeypatch):
    answering(monkeypatch, Answer(200, payload=None))
    with pytest.raises(ProviderError, match="non-JSON body"):
        Skiplagged().anywhere("SAN", DAY)


def test_a_network_failure_is_a_provider_error(monkeypatch):
    def unreachable(address: str, **options) -> Answer:
        raise requests.RequestsError("connection reset")

    monkeypatch.setattr(skiplagged_module.requests, "get", unreachable)
    with pytest.raises(ProviderError, match="connection reset"):
        Skiplagged().search("SAN", "SEA", DAY)


def test_an_empty_answer_holds_no_fares():
    assert parse_anywhere({}, "SAN", DAY).quotes == []
    assert parse_search({}, "SEA", DAY).quotes == []


def test_a_hidden_city_trip_without_a_regular_price_saves_nothing():
    payload = {"trips": [{"city": "CLT", "cost": 9900, "hidden_city": True}]}
    (hidden,) = parse_anywhere(payload, "SAN", DAY).hidden
    assert (hidden.hidden_destination, hidden.ticketed_destination) == ("CLT", "")
    assert (hidden.price, hidden.direct_price) == (99.0, 99.0)


def test_without_a_direct_fare_no_itinerary_counts_as_hidden_city():
    payload = {
        "flights": {"beyond": VIA_SEATTLE},
        "itineraries": {"outbound": [{"flight": "beyond", "one_way_price": 7900}]},
    }
    findings = parse_search(payload, "SEA", DAY)
    assert (findings.quotes, findings.hidden) == ([], [])


def test_an_itinerary_of_an_unlisted_flight_is_skipped():
    listed = SEARCH["itineraries"]["outbound"]
    payload = SEARCH | {"itineraries": {"outbound": [*listed, {"flight": "gone"}]}}
    assert len(parse_search(payload, "SEA", DAY).quotes) == 1


def test_a_connection_lists_its_layovers_and_has_no_duration_when_none_is_given():
    payload = {
        "flights": {"beyond": VIA_SEATTLE},
        "itineraries": {"outbound": [{"flight": "beyond", "one_way_price": 7900}]},
    }
    (quote,) = parse_search(payload, "PDX", DAY).quotes
    assert (quote.stops, quote.via, quote.duration_min) == (1, "SEA:60", None)


def test_the_hidden_city_is_the_first_layover_among_the_arrival_airports():
    long_way = {
        "segments": [
            segment("UA", "SAN", "LAX", 8),
            segment("UA", "LAX", "SEA", 11),
            segment("UA", "SEA", "PDX", 14),
        ]
    }
    payload = {
        "flights": {"nonstop": NONSTOP, "long way": long_way},
        "itineraries": {
            "outbound": [
                {"flight": "nonstop", "one_way_price": 12000},
                {"flight": "long way", "one_way_price": 6000},
            ]
        },
    }
    (hidden,) = parse_search(payload, "SEA", DAY).hidden
    assert (hidden.hidden_destination, hidden.ticketed_destination) == ("SEA", "PDX")
    assert (hidden.via, hidden.carrier) == ("LAX", "UA")
    assert (hidden.price, hidden.direct_price) == (60.0, 120.0)
