from datetime import datetime

import pytest
from fli.models import Airline, Airport, MaxStops, TripType
from fli.models.google_flights.base import FlightLeg, FlightResult
from fli.models.google_flights.explore import ExploreDestination, ExploreResult
from fli.search.exceptions import (
    SearchHTTPError,
    SearchParseError,
    SearchRejectedError,
    SearchTimeoutError,
)

from flighty.providers import (
    ExploreRequest,
    PriceInsight,
    ProviderBlockedError,
    ProviderError,
    SearchRequest,
)
from flighty.providers import google as google_module
from flighty.providers.google import GoogleFlights, airline_name, parse_insight

DAY = "2099-03-08"
TO_TOKYO = SearchRequest(("SAN",), ("NRT",), DAY)
ANYWHERE = ExploreRequest("SAN", "anywhere", DAY)
INSIGHT_PART = [
    None,
    [None, 480.0],
    None,
    None,
    [None, 450.0],
    [None, 700.0],
    None,
    None,
    None,
    None,
    [[[1_700_000_000_000, 520.0], [1_700_086_400_000, 480.0]]],
]
PAGE = [[None, None, None, None, "session"], None, None, None, None, INSIGHT_PART]
SEARCH_FAILURES = [
    (SearchRejectedError(13), ProviderBlockedError),
    (SearchParseError("no flights array"), ProviderBlockedError),
    (SearchHTTPError("too many requests", status_code=429), ProviderBlockedError),
    (SearchHTTPError("forbidden", status_code=403), ProviderBlockedError),
    (SearchHTTPError("server error", status_code=500), ProviderError),
    (SearchTimeoutError("timed out"), ProviderError),
]
EXPLORE_FAILURES = [
    (SearchRejectedError(13), ProviderError),
    (SearchRejectedError(9), ProviderBlockedError),
    (SearchParseError("no destinations"), ProviderError),
    (SearchHTTPError("too many requests", status_code=429), ProviderBlockedError),
    (SearchHTTPError("server error", status_code=500), ProviderError),
    (SearchTimeoutError("timed out"), ProviderError),
]


def leg(source: Airport, target: Airport, t_depart: datetime, t_arrive: datetime) -> FlightLeg:
    return FlightLeg(
        airline=Airline.NH,
        flight_number="7",
        departure_airport=source,
        arrival_airport=target,
        departure_datetime=t_depart,
        arrival_datetime=t_arrive,
        duration=int((t_arrive - t_depart).total_seconds() // 60),
    )


NONSTOP = FlightResult(
    legs=[leg(Airport.SAN, Airport.NRT, datetime(2099, 3, 8, 11, 0), datetime(2099, 3, 8, 23, 0))],
    price=900.0,
    duration=720,
    stops=0,
)
VIA_LOS_ANGELES = FlightResult(
    legs=[
        leg(Airport.SAN, Airport.LAX, datetime(2099, 3, 8, 8, 15), datetime(2099, 3, 8, 9, 10)),
        leg(Airport.LAX, Airport.NRT, datetime(2099, 3, 8, 10, 45), datetime(2099, 3, 8, 22, 30)),
    ],
    price=640.0,
    duration=855,
    stops=1,
)
UNPRICED = NONSTOP.model_copy(update={"price": None})


def answer_search(monkeypatch, outcome, page: list | None = None) -> list:
    """Makes the search page answer with the flights, or raise, and returns the filters sent."""
    sent = []

    def fetch(session, filters, **options):
        sent.append(filters)
        if isinstance(outcome, Exception):
            raise outcome
        session._capture_session_id(page)
        return outcome

    monkeypatch.setattr(google_module._PayloadKeepingSearch, "_fetch_flights", fetch)
    return sent


def answer_explore(monkeypatch, outcome) -> list:
    """Makes Explore answer with the destinations, or raise, and returns the filters sent."""
    sent = []

    def search(session, filters, **locale):
        sent.append(filters)
        if isinstance(outcome, Exception):
            raise outcome
        return ExploreResult(destinations=outcome)

    monkeypatch.setattr(google_module.SearchExplore, "search", search)
    return sent


def destination(airport: str | None, price: float | None, **fields) -> ExploreDestination:
    return ExploreDestination(
        mid="/m/0", name="Somewhere", destination_airport=airport, price=price, **fields
    )


def test_a_found_flight_becomes_a_quote_with_its_layovers(monkeypatch):
    answer_search(monkeypatch, [VIA_LOS_ANGELES])
    (quote,) = GoogleFlights().search(TO_TOKYO)
    assert quote.key == ("SAN", "NRT", DAY, "")
    assert (quote.price, quote.stops, quote.duration_min) == (640.0, 1, 855)
    assert (quote.carrier, quote.source, quote.cabin) == ("NH", "google", "economy")
    assert (quote.via, quote.t_depart, quote.flight_numbers) == ("LAX:95", "08:15", "NH7 NH7")


def test_flights_without_a_price_or_over_the_stop_limit_are_dropped(monkeypatch):
    answer_search(monkeypatch, [UNPRICED, VIA_LOS_ANGELES, NONSTOP])
    nonstop_only = SearchRequest(("SAN",), ("NRT",), DAY, max_stops=0)
    assert [quote.price for quote in GoogleFlights().search(TO_TOKYO)] == [640.0, 900.0]
    assert [quote.price for quote in GoogleFlights().search(nonstop_only)] == [900.0]


def test_an_empty_search_page_holds_no_quotes(monkeypatch):
    answer_search(monkeypatch, None)
    assert GoogleFlights().search(TO_TOKYO) == []


def test_the_cheapest_quote_comes_with_every_flight_and_the_price_insight(monkeypatch):
    answer_search(monkeypatch, [NONSTOP, VIA_LOS_ANGELES], PAGE)
    findings = GoogleFlights().cheapest(TO_TOKYO)
    history = ((1_700_000_000, 520.0), (1_700_086_400, 480.0))
    assert [quote.price for quote in findings.quotes] == [640.0]
    assert [quote.price for quote in findings.flights] == [900.0, 640.0]
    assert findings.insight == PriceInsight(480.0, 450.0, 700.0, history)
    assert findings.hidden == []


def test_a_page_without_price_insight_still_yields_its_flights(monkeypatch):
    answer_search(monkeypatch, [NONSTOP], page=[[None]])
    findings = GoogleFlights().cheapest(TO_TOKYO)
    assert findings.insight is None
    assert len(findings.quotes) == 1


def test_a_round_trip_is_searched_out_and_back_with_the_stop_limit(monkeypatch):
    sent = answer_search(monkeypatch, [])
    request = SearchRequest(
        ("SAN", "LAX"), ("NRT",), DAY, "2099-03-15", max_stops=1, layover_airports=("SEA", "???")
    )
    GoogleFlights().search(request)
    (filters,) = sent
    out, back = filters.flight_segments
    assert (filters.trip_type, filters.stops) == (TripType.ROUND_TRIP, MaxStops.ONE_STOP_OR_FEWER)
    assert out.departure_airport == [[Airport.SAN, 0], [Airport.LAX, 0]]
    assert back.departure_airport == [[Airport.NRT, 0]]
    assert (out.travel_date, back.travel_date) == (DAY, "2099-03-15")
    assert filters.layover_restrictions.airports == [Airport.SEA]


def test_a_stop_limit_google_has_no_filter_for_is_searched_with_any_stops(monkeypatch):
    sent = answer_search(monkeypatch, [])
    GoogleFlights().search(SearchRequest(("SAN",), ("NRT",), DAY, max_stops=3))
    assert sent[0].stops == MaxStops.ANY
    assert sent[0].layover_restrictions is None


def test_airports_unknown_to_google_are_left_out_of_a_search(monkeypatch):
    sent = answer_search(monkeypatch, [])
    GoogleFlights().search(SearchRequest(("???", "SAN"), ("NRT",), DAY))
    assert sent[0].flight_segments[0].departure_airport == [[Airport.SAN, 0]]


def test_a_search_with_no_known_airport_on_a_side_is_not_sent(monkeypatch):
    sent = answer_search(monkeypatch, [])
    with pytest.raises(ProviderError, match="no known airports among"):
        GoogleFlights().search(SearchRequest(("???",), ("NRT",), DAY))
    assert sent == []


@pytest.mark.parametrize(("failure", "expected"), SEARCH_FAILURES)
def test_a_failed_search_tells_refusals_from_other_errors(monkeypatch, failure, expected):
    answer_search(monkeypatch, failure)
    with pytest.raises(ProviderError) as raised:
        GoogleFlights().cheapest(TO_TOKYO)
    assert type(raised.value) is expected


@pytest.mark.parametrize(("failure", "expected"), EXPLORE_FAILURES)
def test_a_failed_explore_backs_off_only_when_google_shuts_the_client_out(
    monkeypatch, failure, expected
):
    answer_explore(monkeypatch, failure)
    with pytest.raises(ProviderError) as raised:
        GoogleFlights().explore(ANYWHERE)
    assert type(raised.value) is expected


def test_explore_quotes_the_priced_destinations_one_way(monkeypatch):
    found = [
        destination("NRT", 412.0, airline="NH", stops=1, duration_minutes=780),
        destination("CDG", 388.0, departure_date="2099-03-10"),
        destination("SEA", None),
        destination(None, 99.0),
    ]
    answer_explore(monkeypatch, found)
    tokyo, paris = GoogleFlights().explore(ExploreRequest("SAN", "anywhere", DAY, cabin="business"))
    assert tokyo.key == ("SAN", "NRT", DAY, "")
    assert (tokyo.price, tokyo.carrier, tokyo.stops, tokyo.duration_min) == (412.0, "NH", 1, 780)
    assert (tokyo.source, tokyo.cabin) == ("google-explore", "business")
    assert (paris.destination, paris.depart_date) == ("CDG", "2099-03-10")


def test_explore_is_asked_for_the_region_the_stops_and_the_locale(monkeypatch):
    sent = answer_explore(monkeypatch, [])
    GoogleFlights("EUR").explore(ExploreRequest("SAN", "AS", DAY, max_stops=0))
    (filters,) = sent
    assert (filters.origin, filters.trip_type) == (Airport.SAN, TripType.ONE_WAY)
    assert (filters.destination, filters.stops) == (google_module.REGIONS["AS"], MaxStops.NON_STOP)
    assert GoogleFlights("EUR")._locale() == {"currency": "EUR", "language": "en", "country": "US"}


def test_explore_from_an_origin_unknown_to_google_is_not_sent(monkeypatch):
    sent = answer_explore(monkeypatch, [])
    with pytest.raises(ProviderError, match=r"unknown origin \?\?\?"):
        GoogleFlights().explore(ExploreRequest("???", "anywhere", DAY))
    assert sent == []


def test_price_insight_is_read_from_the_page_payload():
    insight = parse_insight(PAGE)
    assert (insight.current_price, insight.typical_low, insight.typical_high) == (
        480.0,
        450.0,
        700.0,
    )
    assert insight.history[0] == (1_700_000_000, 520.0)


@pytest.mark.parametrize(
    "page",
    [
        None,
        [],
        [None] * 6,
        [*PAGE[:5], INSIGHT_PART[:6]],
        [*PAGE[:5], [*INSIGHT_PART[:10], [[["soon", 520.0]]]]],
    ],
    ids=["no page", "empty page", "no insight part", "no history", "unreadable history"],
)
def test_a_page_of_another_shape_has_no_insight(page):
    assert parse_insight(page) is None


def test_an_insight_without_a_real_price_range_is_dropped():
    flat = [*INSIGHT_PART[:4], [None, 700.0], [None, 700.0], *INSIGHT_PART[6:]]
    unpriced = [*INSIGHT_PART[:4], [None, 0.0], *INSIGHT_PART[5:]]
    assert parse_insight([*PAGE[:5], flat]) is None
    assert parse_insight([*PAGE[:5], unpriced]) is None


def test_airline_codes_are_spelled_out_where_the_name_is_known():
    assert airline_name("NK") == "Spirit Airlines"
    assert airline_name("LH") == "Lufthansa"
    assert airline_name("multi") == "Multiple airlines"
    assert airline_name("9W") == Airline["_9W"].value
    assert airline_name("??") == "??"
    assert airline_name(None) == ""
    assert airline_name("") == ""
