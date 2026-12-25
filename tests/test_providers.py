from flighty.providers import (
    ExploreRequest,
    ProbedShape,
    Quote,
    SearchRequest,
    cheapest,
    cheapest_only,
    describe_layovers,
    probed_shape,
)
from flighty.trip import Trip


def quote(price: float, back: str = "", cabin: str = "economy") -> Quote:
    return Quote("SAN", "NRT", "2099-03-01", back, price, 1, "NH", 700, "", "google", cabin)


def test_a_quote_names_its_trip_route_and_kind():
    round_trip = quote(900.0, back="2099-03-08", cabin="business")
    assert round_trip.kind == "rt"
    assert round_trip.key == ("SAN", "NRT", "2099-03-01", "2099-03-08")
    assert round_trip.route == ("SAN", "NRT", "rt")
    assert round_trip.trip == Trip("SAN", "NRT", "2099-03-01", "2099-03-08", "business")
    assert quote(500.0).route == ("SAN", "NRT", "ow")


def test_the_cheapest_of_no_quotes_is_nothing():
    assert cheapest([]) is None
    assert cheapest_only([]) == []


def test_only_the_cheapest_quote_of_a_search_is_kept():
    dear, cheap = quote(700.0), quote(450.0)
    assert cheapest([dear, cheap]) is cheap
    assert cheapest_only([dear, cheap]) == [cheap]


def test_a_search_label_joins_the_airports_and_the_dates():
    one_way = SearchRequest(("SAN", "LAX"), ("NRT", "KIX"), "2099-03-01")
    round_trip = SearchRequest(("SAN",), ("NRT",), "2099-03-01", "2099-03-08")
    assert one_way.label == "SAN+LAX>NRT+KIX 2099-03-01"
    assert round_trip.label == "SAN>NRT 2099-03-01/2099-03-08"


def test_an_explore_label_names_the_region_and_the_cabin():
    request = ExploreRequest("SAN", "AS", "2099-03-01", cabin="business")
    assert request.label == "SAN>AS 2099-03-01 ow business"


def test_a_label_is_read_back_as_the_shape_of_its_request():
    explore = ExploreRequest("SAN", "AS", "2099-03-01", cabin="business")
    search = SearchRequest(("SAN", "LAX"), ("NRT",), "2099-03-01", "2099-03-08")
    swept = ProbedShape(("SAN",), ("AS",), "2099-03-01", "", "business")
    searched = ProbedShape(("SAN", "LAX"), ("NRT",), "2099-03-01", "2099-03-08", "economy")
    assert probed_shape(explore.label) == swept
    assert probed_shape(search.label) == searched
    assert (swept.route, searched.route) == ("SAN>AS", "SAN+LAX>NRT")


def test_layovers_are_described_with_their_waiting_time():
    assert describe_layovers("LIS:130,MAD") == "LIS 2h 10m, MAD"
    assert describe_layovers("HND:65") == "HND 1h 05m"
    assert describe_layovers("") == ""
