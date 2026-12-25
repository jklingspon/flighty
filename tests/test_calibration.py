import json
import math

from flighty.clock import SECONDS_PER_DAY, days_from_today, now
from flighty.db.rows import VerdictRate
from flighty.learn.calibration import calibrate_latest, hit_rates
from flighty.learn.model import train_and_save
from stored import store_row
from timing_data import ROUTE_LEVEL, seed_observations

ENOUGH_OLDER_OBSERVATIONS = 6000
OVERPRICED_USD = 900.0
DAYS_OF_HISTORY = 30
FELL_DAYS_AGO = 15
DEPARTS_SOON = days_from_today(60).isoformat()
DEPARTS_LATER = days_from_today(70).isoformat()


def keep_history(app, depart_date: str, prices_by_days_ago: dict[int, float], **route) -> None:
    t_now = now()
    points = [
        [t_now - days_ago * SECONDS_PER_DAY, price]
        for days_ago, price in sorted(prices_by_days_ago.items(), reverse=True)
    ]
    kept = {"origin": "SAN", "destination": "NRT"} | route
    store_row(
        app,
        "fare_history",
        depart_date=depart_date,
        return_date="",
        fetched_at=t_now,
        points=json.dumps(points),
        **kept,
    )


def overpriced_until_it_fell() -> dict[int, float]:
    days = range(DAYS_OF_HISTORY)
    return {day: OVERPRICED_USD if day > FELL_DAYS_AGO else ROUTE_LEVEL for day in days}


def steady_at_the_usual_price() -> dict[int, float]:
    return dict.fromkeys(range(DAYS_OF_HISTORY), ROUTE_LEVEL)


def trained(app):
    seed_observations(app, ENOUGH_OLDER_OBSERVATIONS)
    train_and_save(app)
    return app


def stored_rates(app) -> dict[str, tuple[int, int]]:
    run_id = app.db.scalar("SELECT MAX(id) FROM model_run")
    return {
        verdict: (rate.signals, rate.drops) for verdict, rate in hit_rates(app.db, run_id).items()
    }


def test_each_verdict_gets_the_share_of_held_out_fares_that_did_drop(app):
    keep_history(app, DEPARTS_SOON, overpriced_until_it_fell())
    keep_history(app, DEPARTS_LATER, steady_at_the_usual_price())
    calibrate_latest(trained(app))
    assert stored_rates(app) == {"wait": (14, 14), "buy": (18, 0)}


def test_a_later_backtest_of_the_same_model_replaces_its_rates(app):
    keep_history(app, DEPARTS_SOON, overpriced_until_it_fell())
    calibrate_latest(trained(app))
    keep_history(app, DEPARTS_LATER, steady_at_the_usual_price())
    calibrate_latest(app)
    assert stored_rates(app) == {"wait": (14, 14), "buy": (18, 0)}


def test_histories_of_unknown_routes_and_points_without_a_price_are_left_out(app):
    keep_history(app, DEPARTS_SOON, steady_at_the_usual_price() | {20: 0.0})
    keep_history(app, DEPARTS_SOON, overpriced_until_it_fell(), destination="CDG")
    keep_history(app, DEPARTS_SOON, overpriced_until_it_fell(), destination="ZZZ")
    calibrate_latest(trained(app))
    assert stored_rates(app) == {"buy": (15, 0)}


def test_nothing_is_stored_without_a_model_or_without_held_out_prices(app):
    keep_history(app, DEPARTS_SOON, overpriced_until_it_fell())
    assert calibrate_latest(app) == []
    app.db.execute("DELETE FROM fare_history")
    assert calibrate_latest(trained(app)) == []
    assert stored_rates(app) == {}


def test_too_few_older_prices_leave_the_model_without_rates(app):
    keep_history(app, DEPARTS_SOON, overpriced_until_it_fell())
    seed_observations(app)
    train_and_save(app)
    assert calibrate_latest(app) == []


def test_a_rate_is_the_dropped_share_of_its_signals():
    assert VerdictRate(run_id=1, verdict="wait", signals=8, drops=6).rate == 0.75
    assert math.isclose(VerdictRate(1, "buy", 3, 1).rate, 1 / 3)
