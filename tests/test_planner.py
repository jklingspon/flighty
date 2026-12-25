from datetime import date

import pytest

from flighty.chain import planner
from flighty.chain.planner import ChainRequest, Coverage
from flighty.chain.solver import Stay
from flighty.links import search_link
from flighty.scan.jobs import Progress
from flighty.trip import Trip
from stored import queued_searches, store_fare

START, END = "2099-03-01", "2099-03-10"
STORED_LINK = "https://www.google.com/travel/flights/booking?tfs=stored"
EVERY_AIRPORT = "SAN, LAX, SEA, PDX, NRT, KIX, OKD, CDG"


def chain(
    home: str = "SAN",
    stops: tuple[str, ...] = ("Tokyo",),
    nights: tuple[int, int] = (3, 4),
    end: str = END,
) -> ChainRequest:
    stays = tuple(Stay(*nights) for _ in stops)
    return ChainRequest(home, stops, stays, date.fromisoformat(START), date.fromisoformat(end))


def one_way(app, origin: str, destination: str, day: str, price: float, **fields) -> None:
    store_fare(app, origin=origin, destination=destination, depart_date=day, price=price, **fields)


def flown(leg) -> tuple[str, str, str, float]:
    return (leg.origin, leg.destination, leg.date, leg.price)


def test_a_chain_counts_its_days_from_the_start_of_the_window():
    request = chain()
    assert request.days == 10
    assert request.day_of("2099-03-04") == 3


def test_the_tag_names_the_places_and_dates_but_not_the_stays():
    tag = chain().tag
    assert tag.startswith("chain:")
    assert chain(nights=(1, 9)).tag == tag
    assert chain(end="2099-03-11").tag != tag
    assert chain(stops=("Paris",)).tag != tag


def test_the_cheapest_stored_one_ways_make_the_itinerary(app):
    one_way(app, "SAN", "NRT", "2099-03-01", 400.0, carrier="LH", link=STORED_LINK)
    one_way(app, "SAN", "NRT", "2099-03-02", 450.0)
    one_way(app, "NRT", "SAN", "2099-03-04", 300.0)
    one_way(app, "NRT", "SAN", "2099-03-05", 250.0)
    solution = planner.solve(app, chain())
    (itinerary,) = solution.itineraries
    out, home = itinerary.legs
    assert (itinerary.total, itinerary.order) == (650.0, ["Tokyo"])
    assert flown(out) == ("SAN", "NRT", "2099-03-01", 400.0)
    assert flown(home) == ("NRT", "SAN", "2099-03-05", 250.0)
    assert (out.airline, out.link) == ("Lufthansa", STORED_LINK)
    assert home.link == search_link(Trip("NRT", "SAN", "2099-03-05"), "USD")
    assert solution.coverage == Coverage(known=4, needed=20)


def test_a_stay_shorter_than_its_bounds_leaves_no_itinerary(app):
    one_way(app, "SAN", "NRT", "2099-03-01", 400.0)
    one_way(app, "NRT", "SAN", "2099-03-02", 300.0)
    assert planner.solve(app, chain()).itineraries == []


def test_round_trips_and_expired_fares_are_not_legs(app):
    one_way(app, "SAN", "NRT", "2099-03-01", 400.0)
    one_way(app, "NRT", "SAN", "2099-03-04", 300.0, state="expired")
    one_way(app, "NRT", "SAN", "2099-03-05", 300.0, return_date="2099-03-09")
    solution = planner.solve(app, chain())
    assert solution.itineraries == []
    assert solution.coverage.known == 1


def test_the_cheaper_airport_of_a_place_is_flown(app):
    one_way(app, "SAN", "NRT", "2099-03-01", 400.0)
    one_way(app, "LAX", "NRT", "2099-03-01", 350.0)
    one_way(app, "NRT", "LAX", "2099-03-04", 300.0)
    one_way(app, "SAN", "LAX", "2099-03-01", 60.0)
    solution = planner.solve(app, chain(home="SAN, LAX"))
    (itinerary,) = solution.itineraries
    assert [flown(leg) for leg in itinerary.legs] == [
        ("LAX", "NRT", "2099-03-01", 350.0),
        ("NRT", "LAX", "2099-03-04", 300.0),
    ]
    assert solution.coverage.known == 2


def test_two_stops_are_listed_in_each_order_cheapest_first(app):
    one_way(app, "SAN", "NRT", "2099-03-01", 400.0)
    one_way(app, "NRT", "CDG", "2099-03-04", 300.0)
    one_way(app, "CDG", "SAN", "2099-03-07", 500.0)
    one_way(app, "SAN", "CDG", "2099-03-01", 600.0)
    one_way(app, "CDG", "NRT", "2099-03-04", 300.0)
    one_way(app, "NRT", "SAN", "2099-03-07", 400.0)
    solution = planner.solve(app, chain(stops=("Tokyo", "Paris")))
    found = [(itinerary.total, itinerary.order) for itinerary in solution.itineraries]
    assert found == [(1200.0, ["Tokyo", "Paris"]), (1300.0, ["Paris", "Tokyo"])]
    assert solution.coverage == Coverage(known=6, needed=60)


def test_a_place_without_airports_is_refused(app):
    with pytest.raises(ValueError, match="no airports found for Atlantis, Mu"):
        planner.solve(app, chain(stops=("Atlantis", "Tokyo", "Mu")))


def test_a_place_is_searched_from_at_most_seven_airports(app):
    solution = planner.solve(app, chain(home=EVERY_AIRPORT, stops=("CDG",)))
    assert solution.nodes == [("SAN", "LAX", "SEA", "PDX", "NRT", "KIX", "OKD"), ("CDG",)]


def test_a_scan_queues_each_missing_leg_once(app):
    one_way(app, "SAN", "NRT", "2099-03-02", 400.0)
    request = chain(end="2099-03-03")
    assert planner.scan_missing_legs(app, request) == 5
    searches = queued_searches(app)
    outbound_days = [search.depart_date for search in searches if search.origins == ("SAN",)]
    inbound_days = [search.depart_date for search in searches if search.origins == ("NRT",)]
    assert outbound_days == ["2099-03-01", "2099-03-03"]
    assert inbound_days == ["2099-03-01", "2099-03-02", "2099-03-03"]
    assert {(search.return_date, search.max_stops) for search in searches} == {("", 2)}
    assert app.db.scalar("SELECT COUNT(*) FROM job WHERE tag = ?", (request.tag,)) == 5
    assert planner.solve(app, request).progress == Progress(queued=5, finished=0)


def test_a_scan_stops_at_its_job_limit(app, monkeypatch):
    monkeypatch.setattr(planner, "MAX_SCAN_JOBS", 4)
    assert planner.scan_missing_legs(app, chain()) == 4
    assert len(queued_searches(app)) == 4
