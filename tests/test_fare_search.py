from datetime import date, timedelta

import pytest

from api_client import api_client
from flighty.api import fare_search
from flighty.clock import now
from stored import queued_searches, store_fare, store_row

FRIDAY = "2099-03-06"
SATURDAY = "2099-03-07"
BACK = "2099-03-16"
SOON = (date.today() + timedelta(days=30)).isoformat()
LATER = (date.today() + timedelta(days=60)).isoformat()


@pytest.fixture
def client(app):
    store_row(app, "watch_group", name="SoCal", role="origin", spec="SAN, LAX")
    return api_client(app)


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
    searches = queued_searches(app)
    assert queued == len(searches) > 0
    assert client.get("/api/fares", params=wanted).json()["progress"]["queued"] == queued
    assert client.post("/api/fares/search", json=wanted).json()["queued"] == 0
    for search in searches:
        stay = date.fromisoformat(search.return_date) - date.fromisoformat(search.depart_date)
        assert SOON <= search.depart_date <= LATER
        assert 7 <= stay.days <= 14
        assert set(search.origins) == {"SAN", "LAX"}
        assert search.max_stops == 1


def test_a_live_search_skips_dates_that_were_priced_today(app, client):
    wanted = {"destinations": "NRT", "trip": "ow", "depart_from": SOON, "depart_to": SOON}
    store_fare(app, depart_date=SOON, last_seen=now())
    assert client.post("/api/fares/search", json=wanted).json()["queued"] == 0


def test_a_live_search_keeps_to_the_chosen_weekdays(app, client):
    wanted = {"destinations": "NRT", "trip": "ow", "weekdays": "fri"}
    assert client.post("/api/fares/search", json=wanted).json()["queued"] > 0
    departures = [date.fromisoformat(search.depart_date) for search in queued_searches(app)]
    assert {day.strftime("%a") for day in departures} == {"Fri"}


def test_a_live_search_needs_a_destination(client):
    refusal = client.post("/api/fares/search", json={"destinations": " "})
    assert refusal.status_code == 400
