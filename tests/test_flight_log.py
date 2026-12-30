from flighty.clock import now
from flighty.providers import Quote
from flighty.scan import flight_log
from flighty.scan.flight_log import TrackedFlight

SECOND_LOOK = now()
FIRST_LOOK = SECOND_LOOK - 3600


def flight(price: float, numbers: str = "AS1180", source: str = "google") -> Quote:
    return Quote(
        "SAN", "SEA", "2099-03-08", "", price, 0, "AS", 180, "", source, flight_numbers=numbers
    )


def stored_prices(app) -> list[tuple[str, float]]:
    rows = app.db.query("SELECT source, last_price FROM flight")
    return [(row["source"], row["last_price"]) for row in rows]


def tracked_prices(app) -> dict[str, float]:
    flights = flight_log.route_flights(app.db, "SAN", "SEA", limit=5)
    return {seen.flight_numbers: seen.last_price for seen in flights}


def tracked(app) -> TrackedFlight:
    return flight_log.route_flights(app.db, "SAN", "SEA", limit=5)[0]


def test_a_price_change_adds_a_point_to_the_same_flight(app):
    flight_log.record(app.db, [flight(120.0)], FIRST_LOOK)
    flight_log.record(app.db, [flight(95.0)], SECOND_LOOK)
    seen = tracked(app)
    assert (seen.first_price, seen.last_price, seen.low_price) == (120.0, 95.0, 95.0)
    assert flight_log.price_points(app.db, seen.id) == [(FIRST_LOOK, 120.0), (SECOND_LOOK, 95.0)]


def test_an_unchanged_price_adds_no_point(app):
    flight_log.record(app.db, [flight(120.0)], FIRST_LOOK)
    flight_log.record(app.db, [flight(120.0)], SECOND_LOOK)
    assert tracked(app).price_changes == 0


def test_each_flight_of_one_search_is_tracked_on_its_own(app):
    flight_log.record(app.db, [flight(120.0), flight(90.0, numbers="AS482")], FIRST_LOOK)
    flight_log.record(app.db, [flight(120.0), flight(80.0, numbers="AS482")], SECOND_LOOK)
    assert tracked_prices(app) == {"AS1180": 120.0, "AS482": 80.0}
    assert app.db.scalar("SELECT COUNT(*) FROM flight_price") == 3


def test_a_price_that_returns_to_an_earlier_level_is_a_new_point(app):
    for price in (120.0, 95.0, 120.0):
        flight_log.record(app.db, [flight(price)], FIRST_LOOK)
    points = flight_log.price_points(app.db, tracked(app).id)
    assert [price for _, price in points] == [120.0, 95.0, 120.0]


def test_departed_flights_are_forgotten_with_their_prices(app):
    flight_log.record(app.db, [flight(120.0)], FIRST_LOOK)
    app.db.execute("UPDATE flight SET depart_date = '2001-01-01'")
    flight_log.forget_departed(app.db)
    assert app.db.scalar("SELECT COUNT(*) FROM flight") == 0
    assert app.db.scalar("SELECT COUNT(*) FROM flight_price") == 0


def test_a_price_from_google_replaces_that_of_another_source_for_good(app):
    flight_log.record(app.db, [flight(120.0, source="kiwi")], FIRST_LOOK)
    assert stored_prices(app) == [("kiwi", 120.0)]
    assert flight_log.route_flights(app.db, "SAN", "SEA", limit=5) == []
    flight_log.record(app.db, [flight(150.0)], SECOND_LOOK)
    flight_log.record(app.db, [flight(90.0, source="kiwi")], SECOND_LOOK)
    assert stored_prices(app) == [("google", 150.0)]
    seen = tracked(app)
    assert (seen.first_price, seen.first_seen, seen.low_price) == (150.0, SECOND_LOOK, 150.0)
    assert flight_log.price_points(app.db, seen.id) == [(SECOND_LOOK, 150.0)]


def test_flights_without_numbers_are_not_tracked(app):
    flight_log.record(app.db, [flight(120.0, numbers="")], FIRST_LOOK)
    assert flight_log.route_flights(app.db, "SAN", "SEA", limit=5) == []
