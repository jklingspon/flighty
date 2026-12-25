from flighty.alerts.rules import WatchRule
from flighty.providers import Quote, SearchRequest
from flighty.scan import jobs, split

CELL = ("2099-03-08", "2099-03-18")
T_DEPART = "2099-03-08T15:40"
FLIGHT_NUMBERS = "AF65"
PARIS = WatchRule(
    id=1,
    name="Paris",
    origins=frozenset({"LAX"}),
    destinations=frozenset({"CDG"}),
    trip="rt",
    depart_from="",
    depart_to="",
    min_nights=5,
    max_nights=14,
    max_price=900.0,
    max_stops=1,
)
OSAKA = WatchRule(
    id=2,
    name="Osaka",
    origins=frozenset({"LAX"}),
    destinations=frozenset({"KIX"}),
    trip="rt",
    depart_from="",
    depart_to="",
    min_nights=5,
    max_nights=14,
    max_price=900.0,
    max_stops=1,
)


def store_through_fare(app, rule: WatchRule, price: float) -> None:
    app.db.execute(
        "INSERT INTO hunt_cell(rule_id, depart_date, return_date, price, searched_at) "
        "VALUES (?, ?, ?, ?, 0)",
        (rule.id, *CELL, price),
    )


def run_queued_searches(app, price: float) -> list[SearchRequest]:
    requests = []
    while job := jobs.next_search_job(app.db):
        request = job.request
        quote = Quote(
            request.origins[0],
            request.destinations[0],
            request.depart_date,
            request.return_date,
            price,
            0,
            "AF",
            600,
            "",
            "google",
            t_depart=T_DEPART,
            flight_numbers=FLIGHT_NUMBERS,
        )
        split.record(app.db, jobs.FinishedSearch(job.tag, request, [quote]))
        jobs.finish_job(app.db, job.id, ok=True)
        requests.append(request)
    return requests


def test_two_one_ways_are_priced_in_both_directions(app):
    store_through_fare(app, PARIS, 1000.0)
    split.advance(app.db, app.index, PARIS, app.settings)
    out, back = run_queued_searches(app, 300.0)
    assert (out.origins, out.depart_date, out.return_date) == (("LAX",), CELL[0], "")
    assert (back.origins, back.destinations, back.depart_date) == (("CDG",), ("LAX",), CELL[1])
    (plan,) = split.savings_by_rule(app.db)[PARIS.id]
    assert (plan.plan, plan.total, plan.saving) == (split.ONE_WAYS, 600.0, 400.0)


def test_each_part_keeps_the_departure_and_the_flights_of_its_cheapest_quote(app):
    store_through_fare(app, PARIS, 1000.0)
    split.advance(app.db, app.index, PARIS, app.settings)
    run_queued_searches(app, 300.0)
    (plan,) = split.savings_by_rule(app.db)[PARIS.id]
    flown = {(part.t_depart, part.flight_numbers) for part in plan.parts}
    assert flown == {(T_DEPART, FLIGHT_NUMBERS)}


def test_a_part_without_quotes_has_no_departure_or_flights(app):
    store_through_fare(app, PARIS, 1000.0)
    split.advance(app.db, app.index, PARIS, app.settings)
    job = jobs.next_search_job(app.db)
    split.record(app.db, jobs.FinishedSearch(job.tag, job.request, []))
    stored = app.db.one("SELECT price, t_depart, flight_numbers FROM split_part")
    assert tuple(stored) == (None, "", "")


def test_small_saving_is_not_shown(app):
    store_through_fare(app, PARIS, 640.0)
    split.advance(app.db, app.index, PARIS, app.settings)
    run_queued_searches(app, 300.0)
    assert split.savings_by_rule(app.db) == {}


def test_hub_detour_leaves_a_buffer_at_the_hub(app):
    app.settings.update({"split.hubs": "NRT, CDG"})
    store_through_fare(app, OSAKA, 1500.0)
    split.advance(app.db, app.index, OSAKA, app.settings)
    requests = run_queued_searches(app, 300.0)
    onward = next(request for request in requests if request.origins == ("NRT",))
    assert (onward.depart_date, onward.return_date) == ("2099-03-10", "2099-03-17")
    assert {plan.plan for plan in split.savings_by_rule(app.db)[OSAKA.id]} == {
        split.ONE_WAYS,
        "NRT",
    }


def test_fresh_parts_are_not_searched_again(app):
    store_through_fare(app, PARIS, 1000.0)
    split.advance(app.db, app.index, PARIS, app.settings)
    run_queued_searches(app, 300.0)
    assert split.advance(app.db, app.index, PARIS, app.settings) == 0
    assert jobs.next_search_job(app.db) is None
