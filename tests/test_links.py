from dataclasses import replace
from datetime import datetime

from fli.models import Airline, Airport
from fli.models.google_flights.base import FlightLeg, FlightResult

from flighty.links import BOOKING_PAGE, SEARCH_PAGE, booking_link, search_link
from flighty.providers import SearchRequest
from flighty.providers import google as google_module
from flighty.providers.google import GoogleFlights
from flighty.trip import Trip

OUT, BACK = "2099-03-08", "2099-03-12"
ALASKA_1180 = FlightResult(
    legs=[
        FlightLeg(
            airline=Airline.AS,
            flight_number="1180",
            departure_airport=Airport.SAN,
            arrival_airport=Airport.SEA,
            departure_datetime=datetime(2099, 3, 8, 8, 15),
            arrival_datetime=datetime(2099, 3, 8, 11, 5),
            duration=170,
        )
    ],
    price=120.0,
    duration=170,
    stops=0,
)


def trip(back: str) -> Trip:
    return Trip("SAN", "SEA", OUT, back)


def searched_link(monkeypatch, back: str) -> str:
    def found_flights(search, filters, **locale):
        return [ALASKA_1180]

    monkeypatch.setattr(google_module._PayloadKeepingSearch, "flights", found_flights)
    request = SearchRequest(("SAN",), ("SEA",), OUT, back)
    (quote,) = GoogleFlights("USD").search(request)
    return quote.link


def test_a_one_way_found_by_a_search_links_to_its_booking_page(monkeypatch):
    link = searched_link(monkeypatch, back="")
    assert link.startswith(f"{BOOKING_PAGE}?tfs=")
    assert link.endswith("&hl=en&gl=US&curr=USD")


def test_a_round_trip_found_by_a_search_links_to_the_choice_of_return_flights(monkeypatch):
    link = searched_link(monkeypatch, back=BACK)
    assert link.startswith(f"{SEARCH_PAGE}?tfs=")
    assert link != search_link(trip(BACK), "USD")


def test_a_trip_without_known_flights_links_to_its_search():
    for back in ("", BACK):
        link = search_link(trip(back), "USD")
        assert link.startswith(f"{SEARCH_PAGE}?tfs=")
        assert "q=" not in link
    assert search_link(trip(""), "USD") != search_link(trip(BACK), "USD")


def test_the_search_link_carries_the_cabin_and_accepts_past_dates():
    departed = Trip("SAN", "SEA", "2001-01-01")
    economy = search_link(departed, "USD")
    business = search_link(replace(departed, cabin="business"), "USD")
    assert economy != business


def test_a_stored_link_is_preferred_over_the_search():
    stored = f"{BOOKING_PAGE}?tfs=stored"
    assert booking_link(stored, trip(""), "USD") == stored
    assert booking_link("", trip(""), "USD") == search_link(trip(""), "USD")
