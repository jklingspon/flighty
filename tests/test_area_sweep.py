import pytest

from flighty.clock import days_from_today
from flighty.scan import area_sweep
from flighty.scan.sentinel import Slot
from stored import store_row


@pytest.fixture
def watched(app):
    store_row(app, "watch_group", name="Japan", role="destination", spec="Japan", weight=3.0)
    store_row(app, "watch_group", name="Osaka", role="destination", spec="KIX", weight=1.0)
    store_row(app, "watch_group", name="Seattle", role="destination", spec="SEA", weight=2.0)
    store_row(
        app, "watch_group", name="Paris", role="destination", spec="CDG", weight=5.0, enabled=0
    )
    app.settings.update({"sentinel.origins": "LAX", "sentinel.gateways": 1})
    return app


def test_foreign_groups_are_swept_by_country_and_domestic_ones_by_airport(watched):
    weights = {
        slot.target: slot.weight
        for slot in area_sweep.slots(watched)
        if slot.target not in area_sweep.CONTINENT_NAMES.values()
    }
    assert weights == {"Japan": 3.0, "SEA": 2.0, "KIX": 3.0}


def test_every_continent_is_swept_more_often_than_a_country_of_the_same_interest(watched):
    slots = area_sweep.slots(watched)
    weights = {slot.target: slot.weight for slot in slots if slot.cabin == "economy"}
    assert (weights["Asia"], weights["North America"], weights["Africa"]) == (12.0, 8.0, 4.0)
    assert len(slots) == len({slot.key for slot in slots})


def test_economy_is_swept_both_ways_and_business_as_round_trips_to_far_gateways(watched):
    kinds = {
        (slot.cabin, slot.target): slot.kind
        for slot in area_sweep.slots(watched)
        if slot.cabin == "business"
    }
    economy_to_japan = [slot.kind for slot in area_sweep.slots(watched) if slot.target == "Japan"]
    assert kinds == {("business", "KIX"): "rt"}
    assert economy_to_japan == ["ow", "rt"]


def test_a_country_is_asked_for_by_its_code_over_the_whole_horizon(watched):
    request = area_sweep.request_for(watched, Slot("LAX", "Japan", "economy", kind="ow"))
    assert (request.area, request.area_name, request.nights) == ("JP", "Japan", None)
    assert request.first_date == days_from_today(5).isoformat()
    assert request.last_date == days_from_today(330).isoformat()


def test_a_round_trip_slot_asks_for_any_stay_the_settings_allow(watched):
    watched.settings.update({"trip.min_nights": 3, "trip.max_nights": 21})
    slot = Slot("LAX", "NRT", "business", kind="rt")
    request = area_sweep.request_for(watched, slot)
    assert (request.area, request.nights, request.cabin) == ("NRT", (3, 21), "business")
