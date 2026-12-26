import pytest
from fastapi.testclient import TestClient

from flighty.api.server import create_api
from flighty.clock import now
from flighty.geo.groups import seed_default_groups
from flighty.links import search_link
from flighty.providers import Quote
from flighty.scan import flight_log
from flighty.scan.ingest import ingest_quotes
from flighty.trip import Trip

EXACT = "https://www.google.com/travel/flights/booking?tfs=exact"
WAY_HOME = "https://www.google.com/travel/flights/booking?tfs=home"
USUAL_USD = 600.0


class IdleScanner:
    def __init__(self):
        self.calls = []

    def start(self) -> None:
        self.calls.append("start")

    def stop(self) -> None:
        self.calls.append("stop")

    def arm_count(self) -> int:
        return 0


@pytest.fixture
def scanner():
    return IdleScanner()


@pytest.fixture
def client(app, scanner):
    seed_default_groups(app.db)
    return TestClient(create_api(app, scanner))


def fare(origin: str, price: float, depart: str = "2099-03-01", back: str = "", link: str = ""):
    return Quote(
        origin,
        "NRT",
        depart,
        back,
        price,
        1,
        "NK",
        800,
        "",
        "google",
        "economy",
        "08:15",
        "NK1",
        link,
    )


def seed_usual_prices(app) -> None:
    days = [f"2099-04-{day:02d}" for day in range(1, 13)]
    for origin in ("SAN", "LAX"):
        ingest_quotes(app, [fare(origin, USUAL_USD + int(day[-2:]), day) for day in days])


def test_scanner_runs_for_as_long_as_the_server(app, scanner):
    with TestClient(create_api(app, scanner)):
        assert scanner.calls == ["start"]
    assert scanner.calls == ["start", "stop"]


def test_a_fare_with_a_stored_link_opens_its_flights(app, client):
    ingest_quotes(app, [fare("SAN", 500.0, link=EXACT), fare("LAX", 520.0, "2099-03-02")])
    route = client.get("/api/route?origin=san&destination=nrt").json()
    radar = client.get("/api/radar?origins=SAN,LAX&kind=ow").json()
    assert [found["link"] for found in route["one_ways"]] == [EXACT]
    assert {found["origin"]: found["link"] for found in radar} == {"SAN": EXACT}


def test_a_fare_without_a_stored_link_opens_a_search(app, client):
    ingest_quotes(app, [fare("LAX", 520.0, "2099-03-02")])
    (found,) = client.get("/api/route?origin=LAX&destination=NRT").json()["one_ways"]
    assert found["link"] == search_link(Trip("LAX", "NRT", "2099-03-02"), "USD")
    assert "q=" not in found["link"]


def test_tracked_flights_keep_the_link_of_their_search(app, client):
    flight_log.record(app.db, [fare("SAN", 500.0, link=EXACT)], seen_at=now())
    (flight,) = client.get("/api/route?origin=SAN&destination=NRT").json()["flights"]
    assert (flight["price"], flight["link"]) == (500.0, EXACT)


def test_best_now_links_each_one_way_to_its_own_flight(app, client):
    app.db.execute(
        "INSERT INTO watch_group(name, role, spec) VALUES ('Tokyo', 'destination', 'NRT')"
    )
    app.db.execute(
        "INSERT INTO way_back(away, back_date, price, home, t_depart, flight_numbers, link, "
        "searched_at) VALUES ('NRT', '2099-03-08', 300.0, 'LAX', '17:05', 'ZG24', ?, ?)",
        (WAY_HOME, now()),
    )
    ingest_quotes(app, [fare("SAN", 500.0, link=EXACT)])
    (board,) = [board for board in client.get("/api/best-now").json() if board["group"] == "Tokyo"]
    (trip,) = board["trips"]
    assert (trip["total"], trip["nights"], trip["link"]) == (800.0, 7, EXACT)
    assert (trip["out"]["link"], trip["back"]["link"]) == (EXACT, WAY_HOME)


def test_a_deal_shows_its_flight_and_the_cheaper_home_airport(app, client):
    seed_usual_prices(app)
    ingest_quotes(app, [fare("SAN", 330.0, link=EXACT)])
    ingest_quotes(app, [fare("LAX", 300.0, "2099-03-02")])
    deals = {deal["origin"]: deal for deal in client.get("/api/deals").json()}
    from_san = deals["SAN"]
    assert (from_san["t_depart"], from_san["flight_numbers"]) == ("08:15", "NK1")
    assert from_san["link"] == EXACT
    assert from_san["cheaper_nearby"]["origin"] == "LAX"
    assert from_san["cheaper_nearby"]["price"] == 300.0
    assert deals["LAX"]["cheaper_nearby"] is None


def test_the_cheapest_day_from_the_other_home_airport_is_the_one_offered(app, client):
    seed_usual_prices(app)
    ingest_quotes(app, [fare("SAN", 330.0)])
    ingest_quotes(app, [fare("LAX", 320.0, "2099-03-02"), fare("LAX", 310.0, "2099-03-03")])
    deals = {deal["origin"]: deal for deal in client.get("/api/deals").json()}
    nearby = deals["SAN"]["cheaper_nearby"]
    assert (nearby["origin"], nearby["price"]) == ("LAX", 310.0)
    assert nearby["depart_date"] == "2099-03-03"


@pytest.mark.parametrize("gone", ["state = 'stale'", "depart_date = '2001-03-02'"])
def test_a_fare_that_is_stale_or_has_departed_is_not_offered_as_cheaper(app, client, gone):
    seed_usual_prices(app)
    ingest_quotes(app, [fare("SAN", 330.0)])
    ingest_quotes(app, [fare("LAX", 300.0, "2099-03-02"), fare("LAX", 325.0, "2099-03-03")])
    app.db.execute(f"UPDATE fare SET {gone} WHERE origin = 'LAX' AND price = 300.0")
    deals = {deal["origin"]: deal for deal in client.get("/api/deals").json()}
    assert deals["SAN"]["cheaper_nearby"]["price"] == 325.0


def test_a_round_trip_is_not_offered_as_the_cheaper_way_to_fly_one_way(app, client):
    seed_usual_prices(app)
    ingest_quotes(app, [fare("SAN", 330.0)])
    ingest_quotes(app, [fare("LAX", 200.0, "2099-03-02", back="2099-03-09")])
    deals = {deal["origin"]: deal for deal in client.get("/api/deals").json()}
    assert deals["SAN"]["cheaper_nearby"] is None


def test_an_expired_deal_whose_fare_is_gone_still_shows_its_flight(app, client):
    seed_usual_prices(app)
    ingest_quotes(app, [fare("SAN", 330.0)])
    app.deals.expire(app.db.scalar("SELECT id FROM deal WHERE origin = 'SAN'"), "price rose", 640.0)
    app.db.execute("DELETE FROM fare WHERE depart_date = '2099-03-01'")
    (deal,) = client.get("/api/deals?state=expired").json()
    assert (deal["duration_min"], deal["t_depart"], deal["flight_numbers"]) == (800, "08:15", "NK1")
    assert deal["link"] == search_link(Trip("SAN", "NRT", "2099-03-01"), "USD")
    assert client.get("/api/deals?state=active").json() == []


def test_editing_a_rule_drops_its_old_matches(app, client):
    rule = {"name": "Tokyo", "origins": "LAX", "destinations": "Tokyo", "max_price": 700}
    (created,) = client.post("/api/rules", json=rule).json()
    app.db.execute(
        "INSERT INTO rule_match(rule_id, origin, destination, depart_date, return_date, price, "
        "found_at) VALUES (?, 'LAX', 'NRT', '2099-03-09', '', 650, 0)",
        (created["id"],),
    )
    (edited,) = client.put(f"/api/rules/{created['id']}", json=rule | {"max_price": 600}).json()
    assert (edited["max_price"], edited["matches"]) == (600.0, 0)
    assert client.post("/api/rules", json=rule | {"max_price": 0}).status_code == 422


def test_an_invalid_chain_is_a_bad_request(client):
    assert client.post("/api/chains/solve", json={"home": "SAN"}).status_code == 422
