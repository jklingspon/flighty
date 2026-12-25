import random
from datetime import date

import pytest

from flighty import clock
from flighty.config import Settings
from flighty.geo.groups import WatchGroup
from flighty.providers import Quote, cheapest_only
from flighty.scan.arms import build_arms, pick_arm, pick_dates, record_outcome


def group(group_id: int, role: str, airports: tuple, weight: float = 1.0) -> WatchGroup:
    return WatchGroup(
        group_id, f"g{group_id}", role, ",".join(airports), weight, True, airports, (), ()
    )


def sample_arms(app):
    groups = [group(1, "origin", ("SAN", "LAX")), group(2, "destination", ("NRT", "KIX"), 3.0)]
    return build_arms(groups, Settings(app.db))


def test_each_destination_airport_gets_its_own_search_arm(app):
    search_arms = [arm for arm in sample_arms(app) if arm.kind == "group"]
    assert {arm.destinations for arm in search_arms} == {("NRT",), ("KIX",)}
    assert all(arm.origins == ("SAN", "LAX") for arm in search_arms)


def test_hub_airports_outweigh_the_rest_of_their_group(app):
    groups = [group(1, "origin", ("SAN", "LAX")), group(2, "destination", ("NRT", "KMJ"))]
    arms = build_arms(groups, Settings(app.db), hubs=frozenset({"NRT"}))
    weights = {arm.destinations[0]: arm.weight for arm in arms if arm.kind == "group"}
    assert weights["NRT"] > 5 * weights["KMJ"]


def test_explore_is_never_asked_for_round_trips(app):
    explore_arms = [arm for arm in sample_arms(app) if arm.kind == "explore"]
    assert explore_arms
    assert not any(arm.round_trip for arm in explore_arms)


def test_every_origin_is_explored_worldwide(app):
    explore_arms = [arm for arm in sample_arms(app) if arm.kind == "explore"]
    assert {arm.origins[0] for arm in explore_arms} == {"SAN", "LAX"}
    assert "anywhere" in {arm.region for arm in explore_arms}


def test_picked_dates_respect_trip_settings(app):
    settings = Settings(app.db)
    round_trip = next(arm for arm in sample_arms(app) if arm.kind == "group" and arm.round_trip)
    for _ in range(50):
        depart, back = pick_dates(round_trip, settings)
        assert depart[:7] == round_trip.month or depart > round_trip.month
        assert back > depart


def test_rewarded_arms_are_picked_more_often(app):
    arms = [arm for arm in sample_arms(app) if arm.kind == "group"][:2]
    for _ in range(40):
        record_outcome(app.db, arms[0].id, hit=True)
        record_outcome(app.db, arms[1].id, hit=False)
    picks = [pick_arm(app.db, arms, max_age_h=96).id for _ in range(200)]
    assert picks.count(arms[0].id) > 150


def test_only_the_cheapest_quote_of_a_search_is_kept():
    quotes = [
        Quote("SAN", "NRT", "2030-03-01", "", price, 1, None, None, "", "google")
        for price in (900.0, 450.0, 13000.0)
    ]
    assert [quote.price for quote in cheapest_only(quotes)] == [450.0]
    assert cheapest_only([]) == []


def test_a_light_origin_group_gets_light_skiplagged_searches(app):
    main, minor = group(1, "origin", ("LAX",)), group(2, "origin", ("PSP",), 0.5)
    arms = build_arms([main, minor, group(3, "destination", ("NRT",))], Settings(app.db))
    shares = {arm.origins[0]: arm.share for arm in arms if arm.kind == "skiplagged-route"}
    assert shares == {"LAX": 1.0, "PSP": 0.5}


def test_a_group_is_drawn_by_its_weight_however_many_airports_it_has(app):
    home, small = group(1, "origin", ("LAX",)), group(2, "destination", ("SEA",))
    large = group(3, "destination", ("NRT", "KIX", "OKD", "CDG"), 3.0)
    arms = build_arms([home, small, large], Settings(app.db))
    google_arms = [arm for arm in arms if arm.lane == "google"]
    random.seed(1)
    picks = [pick_arm(app.db, google_arms, max_age_h=96) for _ in range(400)]
    to_seattle = sum(arm.destinations == ("SEA",) for arm in picks)
    assert 70 < to_seattle < 130


def test_a_group_of_any_size_is_searched_on_skiplagged(app):
    codes = tuple(f"X{number:02d}" for number in range(60))
    arms = build_arms([group(1, "origin", ("LAX",)), group(2, "destination", codes)], app.settings)
    searched = {arm.destinations[0] for arm in arms if arm.kind == "skiplagged-route"}
    assert searched == set(codes)


def test_a_month_counts_for_the_part_of_it_that_lies_within_the_horizon(app, monkeypatch):
    late_in_the_month = date(2099, 1, 25)
    monkeypatch.setattr(clock, "today", lambda: late_in_the_month)
    weights = {arm.month: arm.weight for arm in sample_arms(app) if arm.kind == "group"}
    assert weights["2099-01"] == pytest.approx(2 / 31)
    assert weights["2099-03"] == 1.0
