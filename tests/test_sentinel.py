from dataclasses import replace

import pytest

from flighty.clock import SECONDS_PER_HOUR, now
from flighty.providers import Quote, SearchRequest
from flighty.scan import jobs, sentinel
from flighty.scan.ingest import ingest_quotes
from flighty.scan.jobs import FinishedSearch
from stored import store_fare, store_row

WEIGHTS = (("AS", 3.0), ("EU", 1.0))
HORIZON_PRICES = (700.0, 706.0, 710.0, 705.0)
BUSINESS_PRICES = [2400.0, 2500.0, 2600.0, 2500.0] * 2


def sweep_price(price: float, destination: str = "NRT", cabin: str = "business") -> Quote:
    return Quote(
        "LAX", destination, "2099-03-09", "", price, 0, "NH", 700, "", "google-explore", cabin
    )


def collapses_after(app, usual_prices: list[float], price: float) -> list[sentinel.Collapse]:
    for usual in usual_prices:
        sentinel.judge_sweep(app, [sweep_price(usual)])
    return sentinel.judge_sweep(app, [sweep_price(price)])


def test_price_at_half_its_usual_level_is_a_collapse(app):
    (collapse,) = collapses_after(app, BUSINESS_PRICES, 1100.0)
    assert collapse.usual == 2500.0
    assert collapse.quote.cabin == "business"


def test_a_random_date_needs_eight_earlier_prices_and_the_lowest_one_yet(app):
    assert collapses_after(app, BUSINESS_PRICES[:7], 1100.0) == []
    assert collapses_after(app, [2500.0] * 7 + [900.0], 1000.0) == []


def test_ordinary_movement_and_thin_history_raise_nothing(app):
    assert collapses_after(app, BUSINESS_PRICES, 1900.0) == []
    assert sentinel.judge_sweep(app, [sweep_price(900.0, destination="KIX")]) == []


def test_long_haul_fare_below_the_distance_floor_needs_no_history(app):
    (collapse,) = sentinel.judge_sweep(app, [sweep_price(60.0, cabin="economy")])
    assert collapse.reason == "below the per-distance floor"


def know_economy(app, price: float) -> None:
    for day in range(1, 11):
        ingest_quotes(
            app, [Quote("LAX", "NRT", f"2099-03-{day:02d}", "", price, 0, "", 0, "", "google")]
        )


def test_long_haul_business_close_to_the_economy_fare_needs_no_business_history(app):
    know_economy(app, 600.0)
    economy = app.scorer.expected_price("LAX", "NRT", "ow")
    assert sentinel.judge_sweep(app, [sweep_price(economy * 1.6)]) == []
    app.db.execute("DELETE FROM sentinel_price")
    (collapse,) = sentinel.judge_sweep(app, [sweep_price(economy * 1.4)])
    assert collapse.usual == pytest.approx(economy)
    assert collapse.yardstick == f"economy is usually about ${economy:.0f}"


def test_business_is_not_compared_with_an_economy_fare_that_is_only_guessed(app):
    guessed = app.scorer.expected_price("LAX", "NRT", "ow")
    assert sentinel.judge_sweep(app, [sweep_price(guessed * 1.4)]) == []


def test_business_that_always_sells_near_the_economy_fare_is_no_collapse(app):
    know_economy(app, 600.0)
    economy = app.scorer.expected_price("LAX", "NRT", "ow")
    store_row(
        app,
        "sentinel_price",
        origin="LAX",
        destination="NRT",
        cabin="business",
        source="google-explore",
        seen_at=now(),
        depart_date="2099-03-09",
        return_date="",
        price=economy * 1.45,
    )
    assert sentinel.judge_sweep(app, [sweep_price(economy * 1.4)]) == []


def test_a_city_listed_twice_in_a_sweep_is_raised_once(app):
    twice = [sweep_price(60.0, cabin="economy"), sweep_price(55.0, cabin="economy")]
    (collapse,) = sentinel.judge_sweep(app, twice)
    assert collapse.quote.price == 55.0
    assert app.db.scalar("SELECT COUNT(*) FROM sentinel_price") == 1


def test_same_route_is_not_raised_twice_in_a_row(app):
    (collapse,) = collapses_after(app, BUSINESS_PRICES, 1100.0)
    sentinel.store_hit(app.db, collapse)
    assert sentinel.judge_sweep(app, [sweep_price(1000.0)]) == []


def test_live_search_result_is_written_beside_the_collapse(app):
    (collapse,) = collapses_after(app, BUSINESS_PRICES, 1100.0)
    hit_id = sentinel.store_hit(app.db, collapse)
    request = SearchRequest(("LAX",), ("NRT",), "2099-03-09")
    live_search = FinishedSearch(f"sentinel:{hit_id}", request, [sweep_price(1150.0)])
    sentinel.record(app.db, live_search)
    assert app.db.scalar("SELECT confirmed_one_way FROM sentinel_hit") == 1150.0


def cheapest_date(price: float, return_date: str = "2099-03-20") -> Quote:
    quote = sweep_price(price, cabin="economy")
    return replace(quote, source="kiwi", return_date=return_date)


def test_a_collapse_counts_as_checked_when_its_last_search_has_ended(app):
    (collapse,) = sentinel.judge_sweep(app, [sweep_price(60.0, cabin="economy")])
    hit_id = sentinel.store_hit(app.db, collapse)
    tag = f"sentinel:{hit_id}"
    jobs.enqueue_search(app.db, SearchRequest(("LAX",), ("NRT",), "2099-03-09"), 10.0, tag)
    assert sentinel.close_check(app.db, tag) is None
    jobs.finish_job(app.db, jobs.next_search_job(app.db).id, ok=True)
    assert sentinel.close_check(app.db, tag).checked_at == pytest.approx(now(), abs=2)
    assert sentinel.close_check(app.db, "check:LAX-NRT") is None


def test_a_fall_of_a_third_in_the_cheapest_date_of_the_horizon_is_a_collapse(app):
    for price in HORIZON_PRICES:
        assert sentinel.judge_sweep(app, [cheapest_date(price)]) == []
    assert sentinel.judge_sweep(app, [cheapest_date(560.0)]) == []
    (collapse,) = sentinel.judge_sweep(app, [cheapest_date(470.0)])
    assert collapse.reason == "30% or more below its usual cheapest date"


def test_a_price_is_judged_only_against_its_own_source_and_trip_type(app):
    for price in (1500.0, 1600.0, 1700.0, 1800.0):
        sentinel.judge_sweep(app, [sweep_price(price, cabin="economy")])
        sentinel.judge_sweep(app, [cheapest_date(price)])
    assert sentinel.judge_sweep(app, [cheapest_date(400.0, return_date="")]) == []


def test_the_distance_floor_of_a_round_trip_counts_both_directions(app):
    one_way, round_trip = cheapest_date(160.0, return_date=""), cheapest_date(160.0)
    assert sentinel.judge_sweep(app, [one_way]) == []
    assert len(sentinel.judge_sweep(app, [round_trip])) == 1


def swept_ago(app, slot: sentinel.Slot, tried_s: int, swept_s: int | None = None) -> None:
    """Notes that the slot was tried some seconds ago and last swept at the same or another age."""
    t_swept = now() - (tried_s if swept_s is None else swept_s)
    store_row(app, "sentinel_run", slot=slot.key, last_run=now() - tried_s, last_success=t_swept)


def test_slots_rotate_so_the_stalest_runs_next(app):
    every_slot = sentinel.slots(app.settings)
    first = sentinel.next_slot(app.db, every_slot)
    sentinel.mark_run(app.db, first, swept=True)
    assert sentinel.next_slot(app.db, every_slot) != first
    assert len(every_slot) == 24


def test_a_region_of_interest_is_swept_before_a_staler_slot_of_less_interest(app):
    asia, europe = (sentinel.Slot("LAX", region, "economy", weight) for region, weight in WEIGHTS)
    swept_ago(app, asia, tried_s=SECONDS_PER_HOUR)
    swept_ago(app, europe, tried_s=2 * SECONDS_PER_HOUR)
    assert sentinel.next_slot(app.db, [asia, europe]) == asia
    swept_ago_again = 4 * SECONDS_PER_HOUR
    app.db.execute(
        "UPDATE sentinel_run SET last_success = ? WHERE slot = ?",
        (now() - swept_ago_again, europe.key),
    )
    assert sentinel.next_slot(app.db, [asia, europe]) == europe


def test_a_refused_slot_stays_the_stalest_and_is_passed_over_for_a_few_minutes(app):
    refused, swept = sentinel.slots(app.settings)[:2]
    swept_ago(app, swept, tried_s=SECONDS_PER_HOUR)
    swept_ago(app, refused, tried_s=2 * SECONDS_PER_HOUR)
    sentinel.mark_run(app.db, refused, swept=False)
    assert sentinel.next_slot(app.db, [refused, swept]) == swept
    assert sentinel.next_slot(app.db, [refused]) == refused
    app.db.execute(
        "UPDATE sentinel_run SET last_run = last_run - ?", (sentinel.RETRY_REFUSED_AFTER_S,)
    )
    assert sentinel.next_slot(app.db, [refused, swept]) == refused


def test_a_slot_that_is_always_refused_rests_longer_and_longer(app):
    refused, swept = sentinel.slots(app.settings)[:2]
    swept_ago(app, swept, tried_s=0)
    for _ in range(sentinel.REFUSALS_AT_THE_SHORTEST_REST + 1):
        sentinel.mark_run(app.db, refused, swept=False)
    app.db.execute(
        "UPDATE sentinel_run SET last_run = last_run - ?", (sentinel.RETRY_REFUSED_AFTER_S,)
    )
    assert sentinel.next_slot(app.db, [refused, swept]) == swept
    sentinel.mark_run(app.db, refused, swept=True)
    assert app.db.scalar("SELECT refusals FROM sentinel_run WHERE slot = ?", (refused.key,)) == 0


def test_a_refused_run_leaves_the_last_sweep_of_the_slot_as_it_was(app):
    slot = sentinel.slots(app.settings)[0]
    swept_ago(app, slot, tried_s=SECONDS_PER_HOUR)
    sentinel.mark_run(app.db, slot, swept=False)
    tried, swept = app.db.one("SELECT last_run, last_success FROM sentinel_run")
    assert tried - swept >= SECONDS_PER_HOUR
    sentinel.mark_run(app.db, slot, swept=True)
    assert sentinel.oldest_sweep_age_s(app.db, [slot]) < 5


def test_slots_take_the_weight_of_the_heaviest_group_watched_in_their_region(app):
    store_row(app, "watch_group", name="Japan", role="destination", spec="NRT, KIX", weight=3.0)
    store_row(app, "watch_group", name="Osaka", role="destination", spec="KIX", weight=2.0)
    store_row(
        app, "watch_group", name="Paris", role="destination", spec="CDG", weight=4.0, enabled=0
    )
    store_row(app, "watch_group", name="Home", role="origin", spec="SEA", weight=5.0)
    interest = sentinel.interest_by_region(app)
    weights = {slot.target: slot.weight for slot in sentinel.slots(app.settings, interest)}
    assert interest == {"AS": 3.0}
    assert (weights["AS"], weights["EU"], weights["NA"]) == (3.0, 1.0, 1.0)


def test_the_busiest_airports_of_each_enabled_group_are_gateways(app):
    app.settings.update({"sentinel.origins": "LAX, SEA", "sentinel.gateways": 1})
    store_fare(app, destination="KIX")
    store_row(app, "watch_group", name="Japan", role="destination", spec="NRT, KIX", weight=2.0)
    store_row(app, "watch_group", name="Osaka", role="destination", spec="KIX", weight=3.0)
    store_row(app, "watch_group", name="Seattle", role="destination", spec="SEA", weight=1.0)
    store_row(
        app, "watch_group", name="Paris", role="destination", spec="CDG", weight=4.0, enabled=0
    )
    slots = {(slot.origin, slot.target): slot.weight for slot in sentinel.gateway_slots(app)}
    assert slots == {("LAX", "KIX"): 3.0, ("LAX", "SEA"): 1.0, ("SEA", "KIX"): 3.0}
