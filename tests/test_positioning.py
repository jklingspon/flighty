import pytest

from api_client import api_client
from flighty.clock import days_later, now
from flighty.providers import Findings, Quote
from flighty.scan import area_sweep, jobs, positioning, scanner
from flighty.scan.scanner import Scanner
from stored import queued_searches, store_fare, store_row

DEPART, RETURN = "2099-03-10", "2099-03-20"
HOME_PRICE = 900.0


class Kiwi:
    def __init__(self, quotes):
        self.quotes = quotes

    def cheapest_dates(self, request):
        return self.quotes


class Google:
    def __init__(self, prices):
        self.prices = prices

    def cheapest(self, request):
        return Findings(self._quotes(request), [])

    def _quotes(self, request):
        route = (request.origins[0], request.destinations[0])
        price = self.prices.get(route)
        dates = (request.depart_date, request.return_date)
        return [Quote(*route, *dates, price, 0, "FI", 600, "", "google")] if price else []


@pytest.fixture
def home(app):
    store_row(app, "watch_group", name="Home", role="origin", spec="LAX")
    store_row(app, "watch_group", name="Paris", role="destination", spec="CDG", weight=2.0)
    store_fare(app, origin="LAX", destination="CDG", price=HOME_PRICE, return_date="2099-04-09")
    store_fare(app, origin="LAX", destination="SEA", price=90.0, return_date="2099-04-09")
    return app


def swept(price: float, gateway: str = "SEA", destination: str = "CDG") -> Quote:
    return Quote(gateway, destination, DEPART, RETURN, price, 1, "FI", 900, "", "kiwi")


def run_searches(app, prices: dict) -> None:
    app.google = Google(prices)
    lane = Scanner(app)
    while jobs.next_search_job(app.db):
        lane.google_step()


def test_a_home_airport_or_an_unknown_code_is_no_gateway(home):
    home.settings.update({"positioning.gateways": "sea, LAX, QQQ"})
    assert positioning.gateways(home) == ["SEA"]


def test_there_are_no_gateways_without_a_home(app):
    assert positioning.gateways(app) == []


def test_gateways_sweep_round_trips_abroad_less_often_than_home(home):
    slots = area_sweep.gateway_slots(home)
    from_home = {slot.target: slot.weight for slot in area_sweep.slots(home)}
    targets = {slot.target for slot in slots}
    assert {(slot.origin, slot.kind, slot.cabin) for slot in slots} == {("SEA", "rt", "economy")}
    assert "France" in targets
    assert "North America" not in targets
    assert all(slot.weight < from_home[slot.target] for slot in slots)


def test_both_tickets_are_searched_with_a_night_at_the_gateway_each_way(home):
    positioning.store_sweep(home, [swept(400.0)])
    assert positioning.advance(home) == 2
    ticket, leg = queued_searches(home)
    assert (ticket.origins, ticket.destinations) == (("SEA",), ("CDG",))
    assert (ticket.depart_date, ticket.return_date) == (DEPART, RETURN)
    assert (leg.origins, leg.destinations) == (("LAX",), ("SEA",))
    assert (leg.depart_date, leg.return_date) == (days_later(DEPART, -1), days_later(RETURN, 1))
    assert positioning.advance(home) == 0


def test_a_fare_that_cannot_beat_home_is_not_searched(home):
    positioning.store_sweep(home, [swept(860.0), swept(300.0, destination="NRT")])
    assert positioning.advance(home) == 0


def test_a_confirmed_trip_is_shown_beside_the_best_fare_from_home(home):
    positioning.store_sweep(home, [swept(400.0)])
    positioning.advance(home)
    run_searches(home, {("SEA", "CDG"): 420.0, ("LAX", "SEA"): 110.0})
    (trip,) = api_client(home).get("/api/gateway-trips").json()
    assert (trip["total"], trip["saving"]) == (530.0, 370.0)
    assert (trip["leg"]["origin"], trip["leg"]["price"]) == ("LAX", 110.0)
    assert (trip["from_home"]["price"], trip["city"], trip["nights"]) == (900.0, "Paris", 10)
    assert positioning.advance(home) == 0


def test_a_trip_goes_when_a_live_search_finds_no_fare_or_a_dearer_one(home):
    for live_prices in ({("LAX", "SEA"): 90.0}, {("SEA", "CDG"): 850.0, ("LAX", "SEA"): 90.0}):
        positioning.store_sweep(home, [swept(400.0)])
        home.db.execute("UPDATE gateway_fare SET searched_at = 0")
        assert positioning.advance(home) == 2
        run_searches(home, live_prices)
        assert positioning.worthwhile_trips(home) == []


def test_the_fare_from_a_gateway_opens_no_deal_and_the_leg_from_home_is_kept(home):
    positioning.store_sweep(home, [swept(400.0)])
    positioning.advance(home)
    run_searches(home, {("SEA", "CDG"): 60.0, ("LAX", "SEA"): 110.0})
    origins = {row["origin"] for row in home.db.query("SELECT origin FROM fare")}
    assert origins == {"LAX"}


def test_only_a_collapse_that_beats_home_is_raised_from_a_gateway(home, monkeypatch):
    monkeypatch.setattr(scanner.area_sweep, "slots", lambda app: [])
    home.kiwi = Kiwi([swept(150.0), swept(150.0, destination="NRT")])
    Scanner(home).kiwi_step()
    hits = home.db.query("SELECT origin, destination FROM sentinel_hit")
    assert [tuple(hit) for hit in hits] == [("SEA", "CDG")]
    assert home.db.scalar("SELECT COUNT(*) FROM gateway_fare") == 2
    run_searches(home, {("SEA", "CDG"): 150.0})
    assert home.db.scalar("SELECT COUNT(*) FROM fare WHERE origin = 'SEA'") == 0


def test_fares_no_longer_swept_are_dropped(home):
    positioning.store_sweep(home, [swept(400.0)])
    positioning.forget_stale(home.db)
    assert home.db.scalar("SELECT COUNT(*) FROM gateway_fare") == 1
    home.db.execute(
        "UPDATE gateway_fare SET seen_at = ?", (now() - positioning.FORGET_AFTER_S - 60,)
    )
    positioning.forget_stale(home.db)
    assert home.db.scalar("SELECT COUNT(*) FROM gateway_fare") == 0
