from flighty.providers import Quote
from flighty.scan import hidden_trips, jobs

HOME = ("SAN", "LAX")
T_DEPART = "2099-03-12T18:05"
FLIGHT_NUMBERS = "AS482"


def store_hidden_fare(app, price: float, direct_price: float, ticketed: str = "PDX") -> None:
    app.db.execute(
        "INSERT INTO skiplag(origin, hidden_destination, ticketed_destination, depart_date, "
        "price, direct_price, carrier, via, first_seen, last_seen) "
        "VALUES ('SAN', 'SEA', ?, '2099-03-08', ?, ?, 'AS', '', 0, 0)",
        (ticketed, price, direct_price),
    )


def run_queued_searches(app, back_price: float, round_trip_price: float) -> list:
    requests = []
    while job := jobs.next_search_job(app.db):
        request = job.request
        price = round_trip_price if request.return_date else back_price
        quote = Quote(
            request.origins[0],
            request.destinations[0],
            request.depart_date,
            request.return_date,
            price,
            0,
            "AS",
            180,
            "",
            "google",
            t_depart=T_DEPART,
            flight_numbers=FLIGHT_NUMBERS,
        )
        hidden_trips.record(app.db, jobs.FinishedSearch(job.tag, request, [quote]))
        jobs.finish_job(app.db, job.id, ok=True)
        requests.append((job.tag, request))
    return requests


def test_return_leg_flies_home_from_the_hidden_city(app):
    store_hidden_fare(app, price=60.0, direct_price=140.0)
    assert hidden_trips.advance(app.db, HOME, max_stops=1) == 4
    requests = run_queued_searches(app, back_price=70.0, round_trip_price=260.0)
    back = next(request for tag, request in requests if hidden_trips.is_return_leg(tag))
    assert (back.origins, back.destinations, back.return_date) == (("SEA",), HOME, "")
    assert back.depart_date in {"2099-03-12", "2099-03-15"}


def test_pair_is_shown_when_it_clearly_beats_the_round_trip(app):
    store_hidden_fare(app, price=60.0, direct_price=140.0)
    hidden_trips.advance(app.db, HOME, max_stops=1)
    run_queued_searches(app, back_price=70.0, round_trip_price=260.0)
    trips = hidden_trips.worthwhile_trips(app.db)
    assert [(trip.total, trip.saving) for trip in trips] == [(130.0, 130.0)] * 2


def test_the_way_back_keeps_its_departure_and_its_flights(app):
    store_hidden_fare(app, price=60.0, direct_price=140.0)
    hidden_trips.advance(app.db, HOME, max_stops=1)
    run_queued_searches(app, back_price=70.0, round_trip_price=260.0)
    trip = hidden_trips.worthwhile_trips(app.db)[0]
    assert (trip.back_t_depart, trip.back_flight_numbers) == (T_DEPART, FLIGHT_NUMBERS)


def test_pair_is_hidden_when_the_round_trip_is_about_as_cheap(app):
    store_hidden_fare(app, price=60.0, direct_price=140.0)
    hidden_trips.advance(app.db, HOME, max_stops=1)
    run_queued_searches(app, back_price=70.0, round_trip_price=150.0)
    assert hidden_trips.worthwhile_trips(app.db) == []


def test_small_one_way_savings_and_fresh_fares_are_not_priced(app):
    store_hidden_fare(app, price=120.0, direct_price=140.0)
    assert hidden_trips.advance(app.db, HOME, max_stops=1) == 0
    app.db.execute("UPDATE skiplag SET price = 60")
    hidden_trips.advance(app.db, HOME, max_stops=1)
    run_queued_searches(app, back_price=70.0, round_trip_price=260.0)
    assert hidden_trips.advance(app.db, HOME, max_stops=1) == 0


def test_a_trip_sold_under_several_ticketed_ends_is_priced_once_at_its_cheapest(app):
    for ticketed, price in (("PDX", 70.0), ("NRT", 60.0), ("CDG", 65.0)):
        store_hidden_fare(app, price, direct_price=140.0, ticketed=ticketed)
    assert hidden_trips.advance(app.db, HOME, max_stops=1) == 4
    run_queued_searches(app, back_price=70.0, round_trip_price=260.0)
    assert {trip.price for trip in hidden_trips.worthwhile_trips(app.db)} == {60.0}
    assert hidden_trips.advance(app.db, HOME, max_stops=1) == 0
