import json
from dataclasses import replace
from datetime import date, timedelta
from itertools import pairwise

import pytest

from api_client import api_client
from flighty.api import fare_search, live_search
from flighty.clock import now
from flighty.providers import AreaRequest, Quote, SearchRequest
from flighty.scan import flight_log, jobs
from stored import queued_areas, queued_listings, queued_searches, store_fare, store_row

FRIDAY = "2099-03-06"
SATURDAY = "2099-03-07"
BACK = "2099-03-16"
SOON = (date.today() + timedelta(days=30)).isoformat()
LATER = (date.today() + timedelta(days=60)).isoformat()


@pytest.fixture
def client(app):
    store_row(app, "watch_group", name="SoCal", role="origin", spec="SAN, LAX")
    return api_client(app)


def days_from(first: str, count: int) -> list[str]:
    start = date.fromisoformat(first)
    return [(start + timedelta(days=offset)).isoformat() for offset in range(count)]


def prices(client, **wanted) -> list[float]:
    found = client.get("/api/fares", params=wanted).json()
    return [fare["price"] for fare in found["fares"]]


def test_the_cheapest_round_trips_of_a_group_to_a_country_come_first(app, client):
    store_fare(app, origin="SAN", depart_date=FRIDAY, return_date=BACK, price=800)
    store_fare(
        app, origin="LAX", destination="KIX", depart_date=FRIDAY, return_date=BACK, price=700
    )
    store_fare(app, origin="SEA", depart_date=FRIDAY, return_date=BACK, price=300)
    store_fare(app, destination="CDG", depart_date=FRIDAY, return_date=BACK, price=400)
    store_fare(app, depart_date=FRIDAY, price=200)
    assert prices(client, origins="socal", destinations="Japan") == [700, 800]


def test_a_blank_origin_means_every_home_airport_and_a_blank_destination_anywhere(app, client):
    store_fare(app, origin="LAX", destination="CDG", return_date=BACK, price=400)
    store_fare(app, origin="SEA", return_date=BACK, price=300)
    assert prices(client, origins="", destinations="") == [400]


@pytest.mark.parametrize(
    ("limit", "kept"),
    [
        ({"depart_from": SATURDAY}, [600]),
        ({"depart_to": FRIDAY}, [500]),
        ({"min_nights": 10}, [500]),
        ({"max_nights": 9}, [600]),
        ({"max_price": 550}, [500]),
        ({"max_stops": 0}, [600]),
        ({"max_hours": 11}, [600]),
        ({"weekdays": "Sat"}, [600]),
        ({"weekdays": "fri, sat"}, [500, 600]),
        ({"max_price": "", "min_nights": "", "depart_to": ""}, [500, 600]),
    ],
)
def test_each_filter_leaves_out_what_does_not_fit(app, client, limit, kept):
    store_fare(app, depart_date=FRIDAY, return_date=BACK, price=500, stops=1, duration_min=900)
    store_fare(app, depart_date=SATURDAY, return_date=BACK, price=600, stops=0, duration_min=660)
    assert prices(client, **limit) == kept


def test_one_way_fares_are_untouched_by_a_number_of_nights(app, client):
    store_fare(app, depart_date=FRIDAY, price=200)
    store_fare(app, depart_date=FRIDAY, return_date=SATURDAY, price=300)
    assert prices(client, trip="ow", min_nights=7) == [200]
    assert prices(client, trip="any") == [200, 300]


def test_expired_and_departed_fares_are_left_out(app, client):
    store_fare(app, depart_date=FRIDAY, return_date=BACK, state="expired")
    store_fare(app, depart_date="2020-01-01", return_date="2020-01-09")
    assert prices(client) == []


def test_a_destination_can_be_listed_once_at_its_best_price(app, client):
    store_fare(app, depart_date=FRIDAY, return_date=BACK, price=500)
    store_fare(app, depart_date=SATURDAY, return_date=BACK, price=600)
    store_fare(app, destination="KIX", return_date=BACK, price=700)
    assert prices(client, per="destination") == [500, 700]


def test_the_count_covers_the_fares_past_the_end_of_the_list(app, client, monkeypatch):
    monkeypatch.setattr(fare_search, "FARES_SHOWN", 1)
    store_fare(app, depart_date=FRIDAY, return_date=BACK, price=500)
    store_fare(app, depart_date=SATURDAY, return_date=BACK, price=600)
    found = client.get("/api/fares").json()
    assert (found["total"], len(found["fares"])) == (2, 1)


def test_an_unknown_place_is_named_in_the_refusal(client):
    refusal = client.get("/api/fares", params={"destinations": "Japan, Atlantis"})
    assert (refusal.status_code, refusal.json()["detail"]) == (400, "unknown place: Atlantis")


def test_a_live_search_prices_dates_that_fit_the_filter(app, client):
    wanted = {
        "origins": "SoCal",
        "destinations": "Japan",
        "depart_from": SOON,
        "depart_to": LATER,
        "min_nights": 7,
        "max_nights": 14,
        "max_stops": 1,
    }
    queued = client.post("/api/fares/search", json=wanted).json()["queued"]
    searches = [search for search in queued_searches(app) if search.return_date]
    assert queued == app.db.scalar("SELECT COUNT(*) FROM job")
    assert searches
    assert client.get("/api/fares", params=wanted).json()["progress"]["queued"] == queued
    assert client.post("/api/fares/search", json=wanted).json()["queued"] == 0
    for search in searches:
        stay = date.fromisoformat(search.return_date) - date.fromisoformat(search.depart_date)
        assert SOON <= search.depart_date <= LATER
        assert 7 <= stay.days <= 14
        assert set(search.origins) == {"SAN", "LAX"}
        assert search.max_stops == 1


def test_past_the_first_week_a_live_search_skips_dates_that_were_priced_today(app, client):
    wanted = {"destinations": "NRT", "trip": "ow", "depart_from": SOON, "depart_to": LATER}
    for day in days_from(SOON, 31):
        store_fare(app, depart_date=day, last_seen=now())
    client.post("/api/fares/search", json=wanted)
    assert [search.depart_date for search in queued_searches(app)] == days_from(SOON, 7)


def test_a_live_search_asks_for_every_flight_of_the_first_week(app, client):
    client.post("/api/fares/search", json={"origins": "NRT", "destinations": "SoCal"})
    first_week = days_from(date.today().isoformat(), 7)
    google = queued_searches(app)[:7]
    assert [(search.depart_date, search.return_date) for search in google] == [
        (day, "") for day in first_week
    ]
    assert {search.destinations for search in google} == {("LAX", "SAN")}
    assert [listing.depart_date for listing in queued_listings(app)] == first_week


def test_the_route_with_the_most_known_flights_is_listed_first(app, client):
    flight_log.record(app.db, [replace(nonstop_flight("ZG23", 310), origin="SAN")], now())
    wanted = {"destinations": "NRT", "depart_from": SOON}
    client.post("/api/fares/search", json=wanted)
    assert {listing.origin for listing in queued_listings(app)} == {"SAN"}
    two_days = wanted | {"depart_to": days_from(SOON, 2)[-1]}
    client.post("/api/fares/search", json=two_days)
    assert [listing.origin for listing in queued_listings(app)] == ["SAN", "SAN", "LAX", "LAX"]


def test_a_live_search_checks_the_cheapest_old_prices_again(app, client):
    store_fare(app, depart_date=SOON, price=300, last_seen=1)
    store_fare(app, origin="LAX", depart_date=SOON, price=310, last_seen=now())
    client.post("/api/fares/search", json={"destinations": "NRT", "trip": "ow"})
    rows = app.db.query("SELECT payload FROM job WHERE priority = ?", (jobs.CONFIRM_PRIORITY,))
    checked = [jobs.search_request_from(json.loads(row["payload"])) for row in rows]
    assert checked == [SearchRequest(("SAN",), ("NRT",), SOON, "", 2)]


def test_the_old_prices_of_both_one_ways_are_checked_for_a_round_trip(app, client):
    store_fare(app, depart_date=SOON, price=300, last_seen=1)
    store_fare(app, origin="NRT", destination="LAX", depart_date=LATER, price=310, last_seen=1)
    client.post("/api/fares/search", json={"destinations": "NRT"})
    rows = app.db.query("SELECT payload FROM job WHERE priority = ?", (jobs.CONFIRM_PRIORITY,))
    checked = [jobs.search_request_from(json.loads(row["payload"])) for row in rows]
    assert [(search.origins, search.destinations) for search in checked] == [
        (("SAN",), ("NRT",)),
        (("NRT",), ("LAX",)),
    ]


def test_a_live_search_first_asks_for_whole_areas_and_the_whole_period(app, client):
    wanted = {
        "origins": "France",
        "destinations": "SoCal",
        "trip": "ow",
        "depart_from": SOON,
        "depart_to": LATER,
    }
    client.post("/api/fares/search", json=wanted)
    whole_period, by_city, *parts = queued_areas(app)
    assert whole_period == AreaRequest("FR", "LAX,SAN", SOON, LATER, per_city=False)
    assert by_city == replace(whole_period, per_city=True)
    assert (parts[0].first_date, parts[-1].last_date) == (SOON, LATER)
    for part, following in pairwise(parts):
        gap = date.fromisoformat(following.first_date) - date.fromisoformat(part.last_date)
        assert gap.days == 1


def test_a_live_search_for_either_kind_of_trip_asks_for_both(app, client):
    client.post("/api/fares/search", json={"destinations": "NRT", "trip": "any", "min_nights": 7})
    assert {area.nights for area in queued_areas(app)} == {None, (7, 365)}


def test_a_round_trip_is_also_searched_as_two_one_ways(app, client):
    wanted = {"destinations": "NRT", "depart_from": SOON, "depart_to": SOON, "min_nights": 7}
    client.post("/api/fares/search", json=wanted | {"max_nights": 10})
    searched = {(area.origin, area.area, area.nights) for area in queued_areas(app)}
    assert searched == {
        ("LAX,SAN", "NRT", (7, 10)),
        ("LAX,SAN", "NRT", None),
        ("NRT", "LAX,SAN", None),
    }
    (way_back,) = {area for area in queued_areas(app) if area.origin == "NRT" and not area.per_city}
    a_week_later = date.fromisoformat(SOON) + timedelta(days=7)
    assert way_back.first_date == a_week_later.isoformat()


def one_way_pairs(client, **wanted) -> list[tuple[float, int]]:
    found = client.get("/api/fares", params={"destinations": "Japan", **wanted}).json()
    return [(pair["price"], pair["nights"]) for pair in found["one_way_pairs"]]


def test_two_one_ways_out_of_the_same_city_make_a_round_trip(app, client):
    store_fare(app, depart_date=FRIDAY, price=200)
    store_fare(app, origin="NRT", destination="LAX", depart_date=BACK, price=250)
    store_fare(app, origin="NRT", destination="LAX", depart_date="2099-03-20", price=240)
    store_fare(app, origin="KIX", destination="LAX", depart_date=BACK, price=100)
    assert one_way_pairs(client) == [(440, 14), (450, 10)]
    assert one_way_pairs(client, max_nights=12) == [(450, 10)]
    assert one_way_pairs(client, min_nights=12) == [(440, 14)]
    assert one_way_pairs(client, max_price=445) == [(440, 14)]
    assert one_way_pairs(client, trip="ow") == []


def test_the_way_back_is_the_cheapest_of_its_date(app, client):
    store_fare(app, depart_date=FRIDAY, price=200)
    store_fare(app, origin="NRT", destination="LAX", depart_date=BACK, price=250)
    store_fare(app, origin="NRT", destination="SAN", depart_date=BACK, price=230)
    assert one_way_pairs(client) == [(430, 10)]


def test_the_way_back_can_leave_from_another_city(app, client):
    store_fare(app, depart_date=FRIDAY, price=200)
    store_fare(app, depart_date=SATURDAY, price=220)
    store_fare(app, destination="KIX", depart_date=FRIDAY, price=260)
    store_fare(app, origin="KIX", destination="LAX", depart_date=SATURDAY, price=90)
    store_fare(app, origin="KIX", destination="LAX", depart_date=BACK, price=100)
    store_fare(app, origin="NRT", destination="LAX", depart_date=BACK, price=250)
    found = client.get("/api/fares", params={"destinations": "Japan", "min_nights": 5}).json()
    trips = [
        (trip["price"], trip["way_out"]["destination"], trip["way_back"]["origin"])
        for trip in found["open_jaws"]
    ]
    assert trips == [(300, "NRT", "KIX"), (510, "KIX", "NRT")]
    assert found["open_jaws"][0]["gap_km"] == pytest.approx(490, abs=20)
    assert found["one_way_pairs"][0]["gap_km"] == 0


def test_a_dearer_way_out_can_make_the_cheaper_open_trip(app, client):
    store_fare(app, depart_date=FRIDAY, price=200)
    store_fare(app, depart_date="2099-03-10", price=210)
    store_fare(app, origin="KIX", destination="LAX", depart_date="2099-03-20", price=100)
    store_fare(app, origin="KIX", destination="LAX", depart_date="2099-03-12", price=300)
    wanted = {"destinations": "Japan", "max_nights": 10}
    (trip,) = client.get("/api/fares", params=wanted).json()["open_jaws"]
    assert (trip["price"], trip["way_out"]["depart_date"]) == (310, "2099-03-10")


def nonstop_flight(numbers: str, price: float, source: str = "google") -> Quote:
    trip = ("LAX", "NRT", FRIDAY, "")
    return Quote(*trip, price, 0, "ZG", 700, "", source, t_depart="09:05", flight_numbers=numbers)


def test_every_flight_of_a_date_is_listed_with_the_cheapest_fare(app, client):
    store_fare(app, origin="LAX", depart_date=FRIDAY, price=300, flight_numbers="ZG23")
    flight_log.record(app.db, [nonstop_flight("ZG23", 310), nonstop_flight("JL61", 900)], now())
    flight_log.record(app.db, [nonstop_flight("NH5", 950)], seen_at=1)
    wanted = {"destinations": "NRT", "trip": "ow", "per": "flight"}
    found = client.get("/api/fares", params=wanted).json()
    assert [fare["flight_numbers"] for fare in found["fares"]] == ["ZG23", "JL61"]
    dearest = found["fares"][-1]
    assert (dearest["price"], dearest["t_depart"], dearest["zone"]) == (900, "09:05", "PST")
    assert prices(client, destinations="NRT", trip="ow") == [300]


def test_a_live_search_of_one_day_asks_for_every_flight(app, client):
    wanted = {"origins": "LAX", "destinations": "NRT", "trip": "ow"}
    client.post("/api/fares/search", json=wanted | {"depart_from": SOON, "depart_to": SOON})
    assert [area.max_stops for area in queued_areas(app)] == [2, 1, 0]
    listed = jobs.next_skiplagged_job(app.db)
    assert (listed.origin, listed.destination, listed.depart_date) == ("LAX", "NRT", SOON)
    assert listed.tag.startswith(jobs.REQUESTED_TAG_PREFIX)


def test_a_live_search_can_leave_today(app, client):
    today = date.today().isoformat()
    wanted = {"destinations": "NRT", "trip": "ow", "depart_from": "2020-01-01", "depart_to": today}
    client.post("/api/fares/search", json=wanted)
    assert {search.depart_date for search in queued_searches(app)} == {today}


def test_an_area_search_starts_on_the_day_it_is_in_utc(app, client, monkeypatch):
    tomorrow = date.today() + timedelta(days=1)
    monkeypatch.setattr(live_search, "today_in_utc", lambda: tomorrow)
    client.post("/api/fares/search", json={"destinations": "NRT", "trip": "ow"})
    assert min(area.first_date for area in queued_areas(app)) == tomorrow.isoformat()


def test_a_period_in_the_past_has_nothing_to_search(client):
    wanted = {"destinations": "NRT", "depart_to": "2020-01-01"}
    assert client.post("/api/fares/search", json=wanted).json()["queued"] == 0


def test_a_new_live_search_replaces_the_one_still_waiting(app, client):
    client.post("/api/fares/search", json={"destinations": "NRT", "trip": "ow"})
    client.post("/api/fares/search", json={"destinations": "CDG", "trip": "ow"})
    assert {search.destinations for search in queued_searches(app)} == {("CDG",)}
    assert {area.area for area in queued_areas(app)} == {"CDG"}


def test_the_search_says_until_when_google_is_paused(app, client):
    assert client.get("/api/fares").json()["google_paused_until"] == 0
    app.throttles["google"].record_block()
    assert client.get("/api/fares").json()["google_paused_until"] > now()


def test_a_live_search_keeps_to_the_chosen_weekdays(app, client):
    wanted = {"destinations": "NRT", "trip": "ow", "weekdays": "fri"}
    assert client.post("/api/fares/search", json=wanted).json()["queued"] > 0
    departures = [date.fromisoformat(search.depart_date) for search in queued_searches(app)]
    assert {day.strftime("%a") for day in departures} == {"Fri"}


def test_a_live_search_needs_a_destination(client):
    refusal = client.post("/api/fares/search", json={"destinations": " "})
    assert refusal.status_code == 400
