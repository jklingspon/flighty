import pytest

from api_client import api_client
from flighty.clock import now
from flighty.links import search_link
from flighty.trip import Trip
from stored import store_fare, store_row

DEPART, BACK = "2099-03-01", "2099-03-08"
WAY_HOME_LINK = "https://www.google.com/travel/flights/booking?tfs=home"


@pytest.fixture
def client(app):
    store_row(app, "watch_group", name="Home", role="origin", spec="SAN, LAX")
    store_row(app, "watch_group", name="Tokyo", role="destination", spec="NRT")
    store_row(app, "watch_group", name="Paris", role="destination", spec="CDG")
    return api_client(app)


def fly_home(app, back_date: str, price: float | None, carrier: str = "NK") -> None:
    store_row(
        app,
        "way_back",
        away="NRT",
        back_date=back_date,
        price=price,
        home="LAX",
        carrier=carrier,
        t_depart="17:05",
        flight_numbers="NK24",
        link=WAY_HOME_LINK,
        searched_at=now(),
    )


def trips_to(client, group: str) -> list[dict]:
    boards = {board["group"]: board["trips"] for board in client.get("/api/best-now").json()}
    return boards[group]


def test_a_round_trip_is_one_ticket_with_both_directions(app, client):
    store_fare(
        app,
        return_date=BACK,
        price=900.0,
        expected=1200.0,
        z=-2.0,
        carrier="NK",
        t_depart="08:15",
        flight_numbers="NK1",
    )
    (trip,) = trips_to(client, "Tokyo")
    assert (trip["kind"], trip["total"], trip["typical"]) == ("round trip", 900.0, 1200.0)
    assert (trip["nights"], trip["airlines"], trip["bag_fees"]) == (7, "Spirit Airlines", 110)
    assert trip["city"] == "Tokyo"
    assert trip["link"] == search_link(Trip("SAN", "NRT", DEPART, BACK))
    assert trip["out"] == {
        "origin": "SAN",
        "destination": "NRT",
        "date": DEPART,
        "t_depart": "08:15",
        "zone": "PST",
        "flight_numbers": "NK1",
        "link": search_link(Trip("SAN", "NRT", DEPART)),
    }
    assert trip["back"] == {
        "origin": "NRT",
        "destination": "SAN",
        "date": BACK,
        "t_depart": "",
        "zone": "JST",
        "flight_numbers": "",
        "link": search_link(Trip("NRT", "SAN", BACK)),
    }


def test_a_one_way_without_a_known_way_home_is_listed_after_the_complete_trips(app, client):
    store_fare(app, price=300.0, z=-3.0, carrier="NK")
    store_fare(app, return_date=BACK, price=900.0, z=-1.0)
    fly_home(app, "2099-03-30", 250.0)
    fly_home(app, "2099-03-05", None)
    complete, open_ended = trips_to(client, "Tokyo")
    assert (complete["kind"], open_ended["kind"]) == ("round trip", "2 one-ways")
    assert (open_ended["total"], open_ended["back"], open_ended["nights"]) == (300.0, None, None)
    assert (open_ended["typical"], open_ended["bag_fees"]) == (None, 55)
    assert open_ended["out"]["price"] == 300.0


def test_two_one_ways_add_up_the_prices_the_bag_fees_and_the_airlines(app, client):
    store_fare(app, price=300.0, z=-3.0, carrier="NK")
    store_fare(app, return_date=BACK, price=900.0, z=-1.0)
    fly_home(app, "2099-03-05", 280.0, carrier="F9")
    fly_home(app, "2099-03-11", 320.0)
    two_tickets, round_trip = trips_to(client, "Tokyo")
    assert (two_tickets["kind"], round_trip["kind"]) == ("2 one-ways", "round trip")
    assert (two_tickets["total"], two_tickets["nights"]) == (580.0, 4)
    assert two_tickets["airlines"] == "Spirit Airlines, Frontier Airlines"
    assert two_tickets["bag_fees"] == 55 + 60
    assert (two_tickets["back"]["price"], two_tickets["back"]["link"]) == (280.0, WAY_HOME_LINK)
    assert (two_tickets["back"]["origin"], two_tickets["back"]["destination"]) == ("NRT", "LAX")


def test_the_same_airline_both_ways_is_named_once(app, client):
    store_fare(app, price=300.0, z=-3.0, carrier="NK")
    fly_home(app, "2099-03-05", 280.0, carrier="NK")
    (trip,) = trips_to(client, "Tokyo")
    assert trip["airlines"] == "Spirit Airlines"


def test_groups_come_in_the_order_of_their_most_underpriced_fare(app, client):
    store_fare(app, destination="NRT", z=-1.0)
    store_fare(app, destination="CDG", z=-2.0)
    groups = [board["group"] for board in client.get("/api/best-now").json()]
    assert groups == ["Paris", "Tokyo"]


def test_without_scored_fares_the_board_is_empty(app, client):
    store_fare(app, destination="NRT", z=None)
    assert client.get("/api/best-now").json() == []
