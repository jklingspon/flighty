import pytest

from api_client import api_client
from flighty.config import DEFAULT_SETTINGS
from stored import store_fare, store_row


@pytest.fixture
def client(app):
    return api_client(app)


def test_an_airport_search_answers_with_code_city_country_and_name(client):
    assert client.get("/api/airports?q=tokyo").json() == [
        {"iata": "NRT", "city": "Tokyo", "country": "Japan", "name": "Narita"}
    ]


def test_an_airport_search_puts_the_exact_code_first(client):
    found = client.get("/api/airports?q=sea").json()
    assert found[0]["iata"] == "SEA"
    assert client.get("/api/airports?q=atlantis").json() == []


def test_an_airport_search_needs_a_query(client):
    assert client.get("/api/airports").status_code == 422


def test_settings_start_at_their_defaults(client):
    assert client.get("/api/settings").json() == DEFAULT_SETTINGS


def test_a_route_is_looked_up_whatever_the_case_of_its_codes(app, client):
    store_fare(app, origin="SAN", destination="NRT", price=500.0)
    route = client.get("/api/route?origin=san&destination=nrt").json()
    assert (route["origin"]["iata"], route["destination"]["city"]) == ("SAN", "Tokyo")
    assert [fare["price"] for fare in route["one_ways"]] == [500.0]
    assert route["round_trips"] == []


def test_a_route_needs_both_ends(client):
    assert client.get("/api/route?origin=SAN").status_code == 422


def test_the_radar_reads_its_origins_from_the_enabled_origin_groups(app, client):
    store_row(app, "watch_group", name="Home", role="origin", spec="SAN")
    store_row(app, "watch_group", name="Away", role="origin", spec="SEA", enabled=0)
    store_fare(app, origin="SAN", destination="NRT", return_date="2099-03-08", z=-1.0)
    store_fare(app, origin="SEA", destination="CDG", return_date="2099-03-08", z=-2.0)
    watched = client.get("/api/radar").json()
    named = client.get("/api/radar?origins=SEA").json()
    assert [fare["origin"] for fare in watched] == ["SAN"]
    assert [fare["origin"] for fare in named] == ["SEA"]


def test_every_board_of_an_empty_database_is_empty(client):
    empty_lists = (
        "deals",
        "radar",
        "skiplag",
        "throwaways",
        "gateway-trips",
        "hunts",
        "best-now",
        "tips",
        "rules",
    )
    for board in empty_lists:
        assert client.get(f"/api/{board}").json() == []
    assert client.get("/api/hidden-city").json() == {"trips": [], "one_ways": []}
    assert client.get("/api/collapses").json()["hits"] == []
    assert client.get("/api/recall").json()["rows"] == []
    assert client.get("/api/rules/matches").json() == []


def test_a_limit_that_is_no_number_is_refused(client):
    for board in ("deals", "skiplag", "throwaways", "tips", "rules/matches"):
        assert client.get(f"/api/{board}?limit=many").status_code == 422
