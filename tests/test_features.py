import json
import math
from datetime import date

import pytest

from flighty.learn.features import (
    FEATURE_NAMES,
    PriceSample,
    feature_row,
    levels_of,
    price_samples,
    route_levels,
    training_set,
)
from flighty.trip import Trip
from stored import store_row

T_FIRST, T_SECOND, T_THIRD = 4_070_000_000, 4_070_100_000, 4_070_200_000
FRIDAY = "2099-03-06"
USUAL_USD = 600.0
ASIA = 1
EUROPE = 2


def named_features(app, trip: Trip, stops: int | None, seen_day: date) -> dict[str, float]:
    return dict(zip(FEATURE_NAMES, feature_row(app, trip, stops, seen_day), strict=True))


def know_route(app, destination: str, kind: str, observations: int, usual: float) -> None:
    store_row(
        app,
        "route_stat",
        origin="SAN",
        destination=destination,
        kind=kind,
        n=observations,
        median_log=math.log(usual),
        mad_log=0.1,
        min_price=usual / 2,
        updated_at=T_FIRST,
    )


def know_google_range(app, destination: str, low: float, high: float) -> None:
    store_row(
        app,
        "route_insight",
        origin="SAN",
        destination=destination,
        kind="ow",
        typical_low=low,
        typical_high=high,
        samples=3,
        updated_at=T_FIRST,
    )


def observe(app, destination: str, price: float, t_seen: int, **fields) -> None:
    observed = {"depart_date": FRIDAY, "return_date": "", "stops": 1} | fields
    store_row(
        app,
        "observation",
        seen_at=t_seen,
        source="google",
        origin="SAN",
        destination=destination,
        price=price,
        **observed,
    )


def keep_google_history(app, destination: str, points: list) -> None:
    store_row(
        app,
        "fare_history",
        origin="SAN",
        destination=destination,
        depart_date=FRIDAY,
        return_date="",
        fetched_at=T_THIRD,
        points=json.dumps(points),
    )


def test_a_round_trip_is_described_by_its_lead_its_dates_and_its_route(app):
    trip = Trip("SAN", "NRT", FRIDAY, "2099-03-13")
    features = named_features(app, trip, stops=1, seen_day=date(2099, 2, 4))
    assert (features["lead_days"], features["depart_weekday"], features["depart_month"]) == (
        30,
        4,
        3,
    )
    assert (features["nights"], features["is_round_trip"], features["stops"]) == (7, 1.0, 1)
    assert features["log_km"] == pytest.approx(math.log(app.index.distance_km("SAN", "NRT")))
    assert features["destination_continent"] == ASIA


def test_a_one_way_with_unknown_stops_has_no_nights_and_a_marker_for_the_stops(app):
    features = named_features(
        app, Trip("SAN", "CDG", FRIDAY), stops=None, seen_day=date(2099, 3, 6)
    )
    assert (features["nights"], features["is_round_trip"], features["stops"]) == (0, 0.0, -1)
    assert (features["lead_days"], features["destination_continent"]) == (0, EUROPE)


def test_a_trip_to_or_from_an_unknown_airport_has_no_features(app):
    assert feature_row(app, Trip("SAN", "ZZZ", FRIDAY), 0, date(2099, 2, 4)) is None
    assert feature_row(app, Trip("ZZZ", "NRT", FRIDAY), 0, date(2099, 2, 4)) is None


def test_the_usual_price_of_a_route_comes_from_own_history_once_there_is_enough(app):
    know_google_range(app, "NRT", low=400.0, high=900.0)
    know_google_range(app, "CDG", low=400.0, high=900.0)
    know_route(app, "NRT", "ow", observations=5, usual=500.0)
    know_route(app, "CDG", "ow", observations=4, usual=500.0)
    levels = route_levels(app)
    assert levels[("SAN", "NRT", "ow")] == pytest.approx(math.log(500.0))
    assert levels[("SAN", "CDG", "ow")] == pytest.approx(math.log(600.0))
    assert set(levels) == {("SAN", "NRT", "ow"), ("SAN", "CDG", "ow")}


def test_training_targets_are_log_prices_against_the_usual_price_in_order_of_time(app):
    know_route(app, "NRT", "ow", observations=8, usual=USUAL_USD)
    observe(app, "NRT", 2 * USUAL_USD, T_THIRD)
    observe(app, "NRT", USUAL_USD / 2, T_FIRST, stops=0)
    keep_google_history(app, "NRT", [[T_SECOND, USUAL_USD], [T_SECOND + 1, 0]])
    samples = price_samples(app)
    known = training_set(app, samples, route_levels(app))
    stops = known.features[:, FEATURE_NAMES.index("stops")]
    assert [sample.seen_at for sample in samples] == [T_FIRST, T_SECOND, T_THIRD]
    assert list(known.targets) == pytest.approx([-math.log(2), 0.0, math.log(2)])
    assert list(stops) == [0, -1, 1]
    assert known.features.shape == (3, len(FEATURE_NAMES))


def test_prices_of_routes_without_a_usual_price_or_known_airports_are_left_out(app):
    know_route(app, "NRT", "ow", observations=8, usual=USUAL_USD)
    know_route(app, "ZZZ", "ow", observations=8, usual=USUAL_USD)
    observe(app, "NRT", 450.0, T_FIRST, return_date="2099-03-13")
    observe(app, "CDG", 450.0, T_FIRST)
    observe(app, "ZZZ", 450.0, T_FIRST)
    observe(app, "NRT", 450.0, T_SECOND)
    known = training_set(app, price_samples(app), route_levels(app))
    assert list(known.targets) == pytest.approx([math.log(450.0 / USUAL_USD)])


def test_without_prices_the_training_set_is_empty(app):
    assert len(training_set(app, price_samples(app), route_levels(app))) == 0


def test_the_usual_price_within_some_samples_needs_five_of_them():
    tokyo, paris = Trip("SAN", "NRT", FRIDAY), Trip("SAN", "CDG", FRIDAY)
    samples = [PriceSample(tokyo, 1, price, T_FIRST) for price in (400, 500, 600, 700, 5000)]
    samples += [PriceSample(paris, 1, 300.0, T_FIRST)] * 4
    assert levels_of(samples) == {("SAN", "NRT", "ow"): pytest.approx(math.log(600))}
