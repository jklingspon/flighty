import random

import pytest

from flighty.scan import trip_length
from flighty.scan.trip_length import sample_nights, sweep_lengths

DRAWS = 500


def stays(app, shortest: int, longest: int):
    app.settings.update({"trip.min_nights": shortest, "trip.max_nights": longest})
    return app.settings


def test_a_sweep_uses_the_standard_lengths_within_the_allowed_stay(app):
    assert sweep_lengths(app.settings) == [3, 7, 14, 28]
    assert sweep_lengths(stays(app, 5, 14)) == [7, 14]


def test_a_sweep_between_two_standard_lengths_uses_the_shortest_stay(app):
    assert sweep_lengths(stays(app, 4, 6)) == [4]


def test_a_shortest_stay_below_one_night_counts_as_one(app):
    assert sweep_lengths(stays(app, 0, 2)) == [1]
    assert sample_nights(stays(app, 0, 1)) == 1


def test_a_longest_stay_below_the_shortest_is_raised_to_it(app):
    settings = stays(app, 9, 2)
    assert sweep_lengths(settings) == [9]
    assert sample_nights(settings) == 9


def test_sampled_lengths_stay_within_the_bounds_and_reach_both_ends(app):
    random.seed(7)
    settings = stays(app, 2, 6)
    drawn = {sample_nights(settings) for _ in range(DRAWS)}
    assert drawn == {2, 3, 4, 5, 6}


def test_short_trips_are_drawn_more_often_than_long_ones(app):
    random.seed(7)
    settings = stays(app, 1, 60)
    drawn = [sample_nights(settings) for _ in range(DRAWS)]
    up_to_a_week = [nights for nights in drawn if nights <= 7]
    assert len(up_to_a_week) > DRAWS / 3
    assert max(drawn) > 30


@pytest.mark.parametrize(("share", "nights"), [(0.0, 1), (0.5, 7), (1.0, 60)])
def test_the_draw_is_even_on_a_log_scale(app, monkeypatch, share, nights):
    def at_share(low: float, high: float) -> float:
        return low + share * (high - low)

    monkeypatch.setattr(trip_length.random, "uniform", at_share)
    assert sample_nights(app.settings) == nights
