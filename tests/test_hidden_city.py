import pytest

from api_client import api_client
from stored import store_row

DAY = "2099-03-08"
ONE_WAYS_SHOWN = 8


@pytest.fixture
def client(app):
    return api_client(app)


def store_hidden_fare(app, price: float, direct_price: float, **fields) -> int:
    fare = {
        "origin": "SAN",
        "hidden_destination": "SEA",
        "ticketed_destination": "PDX",
        "depart_date": DAY,
        "carrier": "AS",
        "via": "",
        "first_seen": 0,
        "last_seen": 0,
    }
    return store_row(app, "skiplag", price=price, direct_price=direct_price, **(fare | fields))


def price_way_back(app, skiplag_id: int, nights: int, back_price, round_trip_price) -> None:
    store_row(
        app,
        "hidden_trip",
        skiplag_id=skiplag_id,
        nights=nights,
        back_price=back_price,
        back_origin="SEA",
        back_destination="LAX",
        back_carrier="NK",
        round_trip_price=round_trip_price,
        searched_at=0,
    )


def test_hidden_city_fares_are_listed_by_the_share_they_save(app, client):
    store_hidden_fare(app, 90.0, 120.0, depart_date="2099-03-09")
    store_hidden_fare(app, 60.0, 120.0)
    store_hidden_fare(app, 20.0, 200.0, depart_date="2001-03-08")
    best, other = client.get("/api/skiplag").json()
    assert (best["price"], best["direct_price"], best["saving"]) == (60.0, 120.0, 0.5)
    assert (best["airline"], best["city"], best["country"]) == (
        "Alaska Airlines",
        "Seattle",
        "United States",
    )
    assert (best["hidden_destination"], best["ticketed_destination"]) == ("SEA", "PDX")
    assert other["saving"] == 0.25
    assert [fare["price"] for fare in client.get("/api/skiplag?limit=1").json()] == [60.0]


def test_a_hidden_city_missing_from_the_reference_data_is_shown_by_its_code(app, client):
    store_hidden_fare(app, 60.0, 120.0, hidden_destination="ZZZ", carrier=None)
    (fare,) = client.get("/api/skiplag").json()
    assert (fare["city"], fare["country"], fare["airline"]) == ("ZZZ", "", "")


def test_the_board_shows_one_ways_that_save_fifty_dollars_and_thirty_percent(app, client):
    store_hidden_fare(app, 60.0, 140.0)
    store_hidden_fare(app, 200.0, 260.0, depart_date="2099-03-09")
    store_hidden_fare(app, 20.0, 60.0, depart_date="2099-03-10")
    store_hidden_fare(app, 300.0, 600.0, depart_date="2099-03-11")
    store_hidden_fare(app, 10.0, 600.0, depart_date="2001-03-08")
    board = client.get("/api/hidden-city").json()
    shown = [(fare["price"], fare["direct_price"]) for fare in board["one_ways"]]
    assert shown == [(300.0, 600.0), (60.0, 140.0)]
    assert board["trips"] == []


def test_the_board_shows_at_most_eight_one_ways(app, client):
    for day in range(1, ONE_WAYS_SHOWN + 3):
        store_hidden_fare(app, 60.0, 200.0 + day, depart_date=f"2099-04-{day:02d}")
    one_ways = client.get("/api/hidden-city").json()["one_ways"]
    assert len(one_ways) == ONE_WAYS_SHOWN
    assert one_ways[0]["direct_price"] == 200.0 + ONE_WAYS_SHOWN + 2


def test_a_hidden_city_trip_is_shown_with_its_way_back_when_it_beats_the_round_trip(app, client):
    skiplag_id = store_hidden_fare(app, 60.0, 140.0)
    price_way_back(app, skiplag_id, nights=4, back_price=70.0, round_trip_price=260.0)
    price_way_back(app, skiplag_id, nights=7, back_price=70.0, round_trip_price=150.0)
    (trip,) = client.get("/api/hidden-city").json()["trips"]
    assert (trip["nights"], trip["return_date"]) == (4, "2099-03-12")
    assert (trip["total"], trip["round_trip_price"], trip["saving"]) == (130.0, 260.0, 130.0)
    assert (trip["back_origin"], trip["back_destination"]) == ("SEA", "LAX")
    assert (trip["back_carrier"], trip["back_airline"]) == ("NK", "Spirit Airlines")
    assert (trip["airline"], trip["city"], trip["price"]) == ("Alaska Airlines", "Seattle", 60.0)


def test_a_trip_without_a_priced_way_back_or_round_trip_is_not_shown(app, client):
    skiplag_id = store_hidden_fare(app, 60.0, 140.0)
    price_way_back(app, skiplag_id, nights=4, back_price=None, round_trip_price=260.0)
    price_way_back(app, skiplag_id, nights=7, back_price=70.0, round_trip_price=None)
    assert client.get("/api/hidden-city").json()["trips"] == []
