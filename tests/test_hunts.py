from flighty.alerts.rules import WatchRule
from flighty.providers import Quote, SearchRequest
from flighty.scan import hunts, jobs

T_DEPART = "2099-03-08T11:35"
FLIGHT_NUMBERS = "NH105"
TOKYO = WatchRule(
    id=1,
    name="Tokyo",
    origins=frozenset({"LAX", "SAN"}),
    destinations=frozenset({"NRT"}),
    trip="rt",
    depart_from="2099-03-01",
    depart_to="2099-03-15",
    min_nights=5,
    max_nights=9,
    max_price=800.0,
    max_stops=1,
)


def run_queued_searches(app, price_of) -> list[SearchRequest]:
    """Finishes every queued hunt search with the price the given function assigns."""
    requests = []
    while job := jobs.next_search_job(app.db):
        request = job.request
        quote = Quote(
            "LAX",
            "NRT",
            request.depart_date,
            request.return_date,
            price_of(request),
            0,
            "NH",
            700,
            "",
            "google",
            t_depart=T_DEPART,
            flight_numbers=FLIGHT_NUMBERS,
        )
        hunts.record(app.db, jobs.FinishedSearch(job.tag, request, [quote]))
        jobs.finish_job(app.db, job.id, ok=True)
        requests.append(request)
    return requests


def cheap_on_march_eighth(request: SearchRequest) -> float:
    return 500.0 if request.depart_date == "2099-03-08" else 900.0


def test_first_round_covers_the_coarse_grid_with_both_origins(app):
    app.settings.update({"trip.horizon_days": 40000})
    assert hunts.advance(app.db, TOKYO, app.settings) == 9
    requests = run_queued_searches(app, cheap_on_march_eighth)
    assert {request.depart_date for request in requests} == {
        "2099-03-01",
        "2099-03-08",
        "2099-03-15",
    }
    assert all(request.origins == ("LAX", "SAN") for request in requests)


def test_a_date_pair_keeps_the_departure_and_the_flights_of_its_cheapest_quote(app):
    app.settings.update({"trip.horizon_days": 40000})
    hunts.advance(app.db, TOKYO, app.settings)
    run_queued_searches(app, cheap_on_march_eighth)
    flown = app.db.query("SELECT DISTINCT t_depart, flight_numbers FROM hunt_cell")
    assert [tuple(cell) for cell in flown] == [(T_DEPART, FLIGHT_NUMBERS)]


def test_a_date_pair_without_quotes_has_no_departure_or_flights(app):
    app.settings.update({"trip.horizon_days": 40000})
    hunts.advance(app.db, TOKYO, app.settings)
    job = jobs.next_search_job(app.db)
    hunts.record(app.db, jobs.FinishedSearch(job.tag, job.request, []))
    stored = app.db.one("SELECT price, t_depart, flight_numbers FROM hunt_cell")
    assert tuple(stored) == (None, "", "")


def test_later_rounds_search_near_the_cheapest_dates_within_the_rule(app):
    app.settings.update({"trip.horizon_days": 40000})
    hunts.advance(app.db, TOKYO, app.settings)
    run_queued_searches(app, cheap_on_march_eighth)
    hunts.advance(app.db, TOKYO, app.settings)
    finer = run_queued_searches(app, cheap_on_march_eighth)
    departures = {request.depart_date for request in finer}
    assert departures <= {f"2099-03-{day:02d}" for day in range(5, 12)}
    assert "2099-03-07" in departures


def test_round_waits_for_the_previous_one(app):
    app.settings.update({"trip.horizon_days": 40000})
    hunts.advance(app.db, TOKYO, app.settings)
    assert hunts.advance(app.db, TOKYO, app.settings) == 0
