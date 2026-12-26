import json
from dataclasses import replace
from datetime import date, timedelta

from flighty.analysis.audit import AuditedFare
from flighty.analysis.deals import load_deal
from flighty.clock import days_from_today, days_later, nights_between, today
from flighty.db.rows import Deal
from flighty.providers import Quote, SearchRequest
from flighty.scan import jobs
from flighty.scan.ingest import ingest_quotes
from flighty.tips.reader import Tip
from flighty.trip import Trip

DEPART = "2099-03-10"
TOKYO = SearchRequest(("SAN",), ("NRT",), DEPART)
OSAKA = SearchRequest(("SAN",), ("KIX",), DEPART)
PARIS = SearchRequest(("SAN",), ("CDG",), DEPART)
SWEEP_DEPARTURES = 18
LOCAL_TIP = Tip("feed", "title", "link", 0, None, "SAN", ("NRT", "KIX"), id=5)


def open_deal(app, depart_date: str, return_date: str = "") -> Deal:
    mistake_fare = Quote("SAN", "NRT", depart_date, return_date, 40.0, 1, "NH", 700, "", "google")
    ingest_quotes(app, [mistake_fare])
    return load_deal(app.db, app.db.scalar("SELECT id FROM deal"))


def queued_requests(app, tag: str) -> list[SearchRequest]:
    rows = app.db.query("SELECT payload FROM job WHERE tag = ? ORDER BY id", (tag,))
    return [jobs.search_request_from(json.loads(row["payload"])) for row in rows]


def run_next_search(app) -> jobs.SearchJob:
    job = jobs.next_search_job(app.db)
    jobs.finish_job(app.db, job.id, ok=True)
    return job


def nights_of(request: SearchRequest) -> int:
    return nights_between(request.depart_date, request.return_date)


def test_the_highest_priority_runs_first_and_equal_priorities_in_order_of_arrival(app):
    jobs.enqueue_search(app.db, TOKYO, 2.0, "low")
    jobs.enqueue_search(app.db, OSAKA, 9.0, "high, first")
    jobs.enqueue_search(app.db, PARIS, 9.0, "high, second")
    order = [run_next_search(app).tag for _ in range(3)]
    assert order == ["high, first", "high, second", "low"]
    assert jobs.next_search_job(app.db) is None


def test_a_request_leaves_the_queue_as_it_entered(app):
    request = SearchRequest(("SAN", "LAX"), ("NRT",), DEPART, "2099-03-17", 1, ("SEA",), "business")
    jobs.enqueue_search(app.db, request, 5.0, "check")
    job = jobs.next_search_job(app.db)
    assert job.request == request
    assert job.audited is None


def test_a_payload_queued_before_cabins_were_stored_is_an_economy_search():
    old_payload = {
        "origins": ["SAN"],
        "destinations": ["NRT"],
        "depart_date": DEPART,
        "return_date": "",
        "max_stops": 2,
        "layover_airports": [],
    }
    assert jobs.search_request_from(old_payload) == TOKYO


def test_progress_counts_the_waiting_and_the_finished_of_one_tag(app):
    jobs.enqueue_searches(app.db, [TOKYO, OSAKA, PARIS], 5.0, "sweep:SAN-JP")
    jobs.enqueue_search(app.db, TOKYO, 1.0, "another tag")
    succeeded = jobs.next_search_job(app.db)
    jobs.finish_job(app.db, succeeded.id, ok=True)
    failed = jobs.next_search_job(app.db)
    for _ in range(jobs.MAX_ATTEMPTS):
        jobs.finish_job(app.db, failed.id, ok=False)
    assert jobs.progress(app.db, "sweep:SAN-JP") == jobs.Progress(queued=1, finished=2)
    assert jobs.progress(app.db, "unknown") == jobs.Progress(queued=0, finished=0)


def test_a_refused_job_comes_back_after_a_rest_and_is_given_up_after_three_attempts(app):
    jobs.enqueue_search(app.db, TOKYO, 9.0, "refused")
    jobs.enqueue_search(app.db, OSAKA, 1.0, "next")
    for _ in range(jobs.MAX_ATTEMPTS):
        refused = jobs.next_search_job(app.db)
        assert refused.tag == "refused"
        jobs.finish_job(app.db, refused.id, ok=False)
        assert jobs.next_search_job(app.db).tag == "next"
        app.db.execute("UPDATE job SET retry_at = 0")
    assert jobs.next_search_job(app.db).tag == "next"
    assert app.db.scalar("SELECT state FROM job WHERE tag = 'refused'") == "failed"


def test_a_skiplagged_route_is_queued_once_until_its_job_has_run(app):
    jobs.enqueue_skiplagged(app.db, "SAN", "SEA", DEPART)
    jobs.enqueue_skiplagged(app.db, "SAN", "SEA", DEPART)
    job = jobs.next_skiplagged_job(app.db)
    assert (job.origin, job.destination, job.depart_date) == ("SAN", "SEA", DEPART)
    jobs.finish_job(app.db, job.id, ok=True)
    assert jobs.next_skiplagged_job(app.db) is None
    jobs.enqueue_skiplagged(app.db, "SAN", "SEA", DEPART)
    assert jobs.next_skiplagged_job(app.db) is not None


def test_skiplagged_jobs_and_searches_wait_in_separate_queues(app):
    jobs.enqueue_skiplagged(app.db, "SAN", "SEA", DEPART)
    assert jobs.next_search_job(app.db) is None
    jobs.enqueue_search(app.db, TOKYO, 5.0, "check")
    assert jobs.next_skiplagged_job(app.db).destination == "SEA"
    assert jobs.next_search_job(app.db).tag == "check"


def test_a_one_way_deal_is_searched_on_the_three_days_either_side(app):
    deal = open_deal(app, DEPART)
    assert jobs.enqueue_neighbors(app.db, deal, max_stops=1) == 6
    requests = queued_requests(app, jobs.sweep_tag("SAN", "NRT"))
    assert [request.depart_date for request in requests] == [
        "2099-03-07",
        "2099-03-08",
        "2099-03-09",
        "2099-03-11",
        "2099-03-12",
        "2099-03-13",
    ]
    assert all(request.return_date == "" for request in requests)
    assert all(request.max_stops == 1 for request in requests)


def test_a_round_trip_deal_is_searched_on_nearby_days_and_nearby_lengths(app):
    deal = open_deal(app, DEPART, days_later(DEPART, 7))
    assert jobs.enqueue_neighbors(app.db, deal, max_stops=2) == 12
    requests = queued_requests(app, jobs.sweep_tag("SAN", "NRT"))
    shifted = [request for request in requests if request.depart_date != DEPART]
    resized = [request for request in requests if request.depart_date == DEPART]
    assert {nights_of(request) for request in shifted} == {7}
    assert sorted(nights_of(request) for request in resized) == [4, 5, 6, 8, 9, 10]


def test_a_short_round_trip_is_never_shortened_to_no_nights(app):
    deal = open_deal(app, DEPART, days_later(DEPART, 2))
    jobs.enqueue_neighbors(app.db, deal, max_stops=2)
    requests = queued_requests(app, jobs.sweep_tag("SAN", "NRT"))
    resized = [request for request in requests if request.depart_date == DEPART]
    assert sorted(nights_of(request) for request in resized) == [1, 3, 4, 5]


def test_days_that_have_passed_are_left_out_of_the_neighbours_of_a_deal(app):
    deal = open_deal(app, days_from_today(2).isoformat())
    assert jobs.enqueue_neighbors(app.db, deal, max_stops=2) == 4
    requests = queued_requests(app, jobs.sweep_tag("SAN", "NRT"))
    assert min(request.depart_date for request in requests) == days_from_today(1).isoformat()


def test_a_route_sweep_prices_one_ways_and_each_trip_length_across_half_a_year(app):
    assert jobs.enqueue_route_sweep(app.db, app.settings, "SAN", "NRT") == SWEEP_DEPARTURES * 5
    requests = queued_requests(app, jobs.sweep_tag("SAN", "NRT"))
    one_ways = [request for request in requests if not request.return_date]
    round_trips = [request for request in requests if request.return_date]
    first_departure = days_from_today(app.settings.get("trip.min_lead_days") + 2)
    assert one_ways[0].depart_date == first_departure.isoformat()
    assert one_ways[1].depart_date == (first_departure + timedelta(days=10)).isoformat()
    assert len(one_ways) == SWEEP_DEPARTURES
    assert {nights_of(request) for request in round_trips} == {3, 7, 14, 28}
    assert jobs.progress(app.db, jobs.sweep_tag("SAN", "NRT")).queued == SWEEP_DEPARTURES * 5


def test_a_route_sweep_keeps_to_the_trip_lengths_the_user_allows(app):
    app.settings.update({"trip.min_nights": 5, "trip.max_nights": 6})
    assert jobs.enqueue_route_sweep(app.db, app.settings, "SAN", "NRT") == SWEEP_DEPARTURES * 2
    requests = queued_requests(app, jobs.sweep_tag("SAN", "NRT"))
    round_trips = [request for request in requests if request.return_date]
    assert {nights_of(request) for request in round_trips} == {5}


def test_an_audit_search_carries_the_stored_fare_it_is_to_be_compared_with(app):
    stored = AuditedFare("travelpayouts", 512.0, Trip("LAX", "CDG", DEPART, "2099-03-20"))
    jobs.enqueue_audit(app.db, stored, max_stops=1)
    assert jobs.queued_audits(app.db) == 1
    job = jobs.next_search_job(app.db)
    assert job.tag == "audit:travelpayouts"
    assert job.audited == stored
    assert job.request == SearchRequest(("LAX",), ("CDG",), DEPART, "2099-03-20", 1)
    jobs.finish_job(app.db, job.id, ok=True)
    assert jobs.queued_audits(app.db) == 0


def test_a_fare_check_is_queued_once_per_route_and_searches_economy(app):
    business_trip = Trip("SAN", "NRT", DEPART, "", "business")
    jobs.enqueue_fare_check(app.db, business_trip, max_stops=2)
    jobs.enqueue_fare_check(app.db, Trip("SAN", "NRT", "2099-04-01"), max_stops=2)
    assert queued_requests(app, "check:SAN-NRT") == [TOKYO]


def test_a_fare_check_can_be_asked_for_again_after_the_last_one_ran(app):
    jobs.enqueue_fare_check(app.db, Trip("SAN", "NRT", DEPART), max_stops=2)
    run_next_search(app)
    jobs.enqueue_fare_check(app.db, Trip("SAN", "NRT", DEPART), max_stops=2)
    assert jobs.is_queued(app.db, "check:SAN-NRT")


def test_a_published_deal_is_priced_from_all_origins_at_eight_points_of_the_horizon(app):
    jobs.enqueue_tip_check(app.db, LOCAL_TIP, ["SAN", "LAX"], max_stops=2)
    requests = queued_requests(app, "tip:5")
    departures = [date.fromisoformat(request.depart_date) for request in requests]
    assert [(depart - today()).days // 7 for depart in departures] == [3, 6, 9, 13, 18, 24, 30, 39]
    assert [nights_of(request) for request in requests] == [7, 10, 7, 10, 7, 10, 7, 10]
    assert {depart.weekday() for depart in departures} == set(range(7))
    assert all(request.origins == ("SAN", "LAX") for request in requests)
    assert all(request.destinations == ("NRT", "KIX") for request in requests)


def test_a_tip_check_runs_before_a_sweep_queued_earlier(app):
    jobs.enqueue_route_sweep(app.db, app.settings, "SAN", "CDG")
    jobs.enqueue_tip_check(app.db, LOCAL_TIP, ["SAN"], max_stops=2)
    assert jobs.next_search_job(app.db).tag == "tip:5"


def test_a_deal_from_another_city_is_priced_after_the_sweeps(app):
    from_elsewhere = replace(LOCAL_TIP, matched="")
    jobs.enqueue_tip_check(app.db, from_elsewhere, ["SAN"], max_stops=2)
    jobs.enqueue_route_sweep(app.db, app.settings, "SAN", "CDG")
    assert jobs.next_search_job(app.db).tag != "tip:5"


def test_a_collapse_is_checked_one_way_and_as_two_round_trips_in_its_cabin(app):
    collapsed = Quote("LAX", "NRT", DEPART, "", 1100.0, 0, "NH", 700, "", "sweep", "business")
    jobs.enqueue_collapse_check(app.db, 3, collapsed, max_stops=1)
    one_way, week, ten_nights = queued_requests(app, "sentinel:3")
    assert one_way == SearchRequest(("LAX",), ("NRT",), DEPART, "", 1, (), "business")
    assert week.return_date == "2099-03-17"
    assert ten_nights.return_date == "2099-03-20"
    assert {week.cabin, ten_nights.cabin} == {"business"}


def test_a_sale_is_searched_on_the_dates_of_the_deal_on_every_sibling_route(app):
    deal = open_deal(app, DEPART, "2099-03-17")
    jobs.enqueue_sale_siblings(app.db, deal, [("LAX", "NRT"), ("SAN", "KIX")], max_stops=2)
    assert queued_requests(app, f"sale:{deal.id}") == [
        SearchRequest(("LAX",), ("NRT",), DEPART, "2099-03-17", 2),
        SearchRequest(("SAN",), ("KIX",), DEPART, "2099-03-17", 2),
    ]


def test_the_one_way_of_a_round_trip_is_priced_once_per_route_and_date(app):
    round_trip = Trip("SAN", "NRT", DEPART, "2099-03-17")
    jobs.enqueue_one_way_match(app.db, round_trip, max_stops=2)
    run_next_search(app)
    jobs.enqueue_one_way_match(app.db, Trip("SAN", "NRT", DEPART, "2099-03-24"), max_stops=2)
    assert jobs.next_search_job(app.db) is None
    assert queued_requests(app, f"throwaway:SAN-NRT:{DEPART}") == [TOKYO]


def test_a_round_trip_follow_up_returns_within_the_allowed_trip_length(app):
    app.settings.update({"trip.min_nights": 4, "trip.max_nights": 4})
    jobs.enqueue_round_trip_follow_up(app.db, app.settings, "SAN", "NRT", DEPART)
    assert queued_requests(app, "follow:SAN-NRT") == [
        SearchRequest(("SAN",), ("NRT",), DEPART, "2099-03-14", 2)
    ]


def test_follow_ups_are_counted_while_they_wait(app):
    jobs.enqueue_round_trip_follow_up(app.db, app.settings, "SAN", "NRT", DEPART)
    jobs.enqueue_round_trip_follow_up(app.db, app.settings, "SAN", "KIX", DEPART)
    jobs.enqueue_search(app.db, TOKYO, 5.0, "check")
    assert jobs.queued_follow_ups(app.db) == 2
    run_next_search(app)
    run_next_search(app)
    assert jobs.queued_follow_ups(app.db) == 1
