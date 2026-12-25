from flighty.providers import Quote
from flighty.scan import jobs, way_back
from flighty.trip import Trip

HOME = ("SAN", "LAX")
OUT = Trip("SAN", "SEA", "2099-03-08")


def run_queued_searches(app, price_on: dict[str, float]) -> list:
    requests = []
    while job := jobs.next_search_job(app.db):
        request = job.request
        price = price_on[request.depart_date]
        quote = Quote("SEA", "SAN", request.depart_date, "", price, 0, "AS", 180, "", "google")
        way_back.record(app.db, jobs.FinishedSearch(job.tag, request, [quote]))
        jobs.finish_job(app.db, job.id, ok=True)
        requests.append(request)
    return requests


def test_searches_fly_home_from_the_destination_after_a_short_stay(app):
    way_back.advance(app.db, [OUT], HOME, max_stops=1)
    requests = run_queued_searches(app, {"2099-03-12": 80.0, "2099-03-15": 60.0})
    assert [(request.origins, request.destinations) for request in requests] == [
        (("SEA",), HOME)
    ] * 2
    assert all(request.return_date == "" for request in requests)


def test_cheapest_way_home_within_three_weeks_is_offered(app):
    way_back.advance(app.db, [OUT], HOME, max_stops=1)
    run_queued_searches(app, {"2099-03-12": 80.0, "2099-03-15": 60.0})
    back = way_back.cheapest_after(app.db, "SEA", OUT.depart_date)
    assert (back.back_date, back.price, back.home) == ("2099-03-15", 60.0, "SAN")
    assert way_back.cheapest_after(app.db, "SEA", "2099-03-15") is None


def test_fresh_dates_are_not_searched_again(app):
    assert way_back.advance(app.db, [OUT], HOME, max_stops=1) == 2
    assert way_back.advance(app.db, [OUT], HOME, max_stops=1) == 0
    run_queued_searches(app, {"2099-03-12": 80.0, "2099-03-15": 60.0})
    assert way_back.advance(app.db, [OUT], HOME, max_stops=1) == 0
    assert jobs.next_search_job(app.db) is None


def test_the_link_of_the_flight_home_is_kept(app):
    way_back.advance(app.db, [OUT], HOME, max_stops=1)
    job = jobs.next_search_job(app.db)
    request = job.request
    home = Quote("SEA", "SAN", request.depart_date, "", 80.0, 0, "AS", 180, "", "google", link="x")
    way_back.record(app.db, jobs.FinishedSearch(job.tag, request, [home]))
    assert way_back.cheapest_after(app.db, "SEA", OUT.depart_date).link == "x"
