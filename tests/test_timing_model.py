import math
import shutil
from dataclasses import replace
from datetime import date, timedelta
from operator import attrgetter

from factories import stored_fare
from flighty.db.rows import Fare, VerdictRate
from flighty.learn.booking_window import booking_curve, drop_probability
from flighty.learn.model import load_latest, train_and_save
from timing_data import ROUTE_LEVEL, seed_observations

NEVER_BACKTESTED = {}


def fare_departing_in(days: int, price: float) -> Fare:
    depart = (date.today() + timedelta(days=days)).isoformat()
    return stored_fare(depart_date=depart, price=price)


def test_model_recovers_a_known_lead_time_curve(app):
    seed_observations(app)
    report = train_and_save(app)
    assert report.mae_model < report.mae_baseline * 0.5
    model = load_latest(app)
    curve = booking_curve(app, model, fare_departing_in(280, 900.0), math.log(ROUTE_LEVEL))
    best = min(curve.points, key=attrgetter("typical"))
    assert 35 <= best.lead_days <= 90
    assert curve.best_window.from_lead_days >= curve.best_window.to_lead_days


def test_drop_signal_follows_the_curve(app):
    seed_observations(app)
    train_and_save(app)
    model = load_latest(app)
    level = math.log(ROUTE_LEVEL)
    overpriced_early = fare_departing_in(75, 900.0)
    fair_at_the_low = fare_departing_in(55, 600.0)
    leaving_tomorrow = fare_departing_in(1, 900.0)
    assert drop_probability(app, model, overpriced_early, level, NEVER_BACKTESTED).verdict == "wait"
    assert drop_probability(app, model, fair_at_the_low, level, NEVER_BACKTESTED).verdict == "buy"
    assert drop_probability(app, model, leaving_tomorrow, level, NEVER_BACKTESTED).probability == 0


def test_a_backtested_verdict_carries_its_measured_rate(app):
    seed_observations(app)
    train_and_save(app)
    model = load_latest(app)
    rates = {"wait": VerdictRate(run_id=model.run_id, verdict="wait", signals=40, drops=30)}
    signal = drop_probability(
        app, model, fare_departing_in(75, 900.0), math.log(ROUTE_LEVEL), rates
    )
    assert (signal.verdict, signal.measured_rate, signal.backtested) == ("wait", 0.75, 40)
    unmeasured = drop_probability(
        app, model, fare_departing_in(55, 600.0), math.log(ROUTE_LEVEL), rates
    )
    assert (unmeasured.measured_rate, unmeasured.backtested) == (None, 0)


def test_model_loads_after_the_data_directory_moves(app, tmp_path):
    seed_observations(app)
    train_and_save(app)
    moved_dir = tmp_path / "moved"
    shutil.move(app.env.data_dir / "models", moved_dir / "models")
    app.env = replace(app.env, data_dir=moved_dir)
    assert load_latest(app) is not None


def test_model_saved_under_an_absolute_path_still_loads(app):
    seed_observations(app)
    train_and_save(app)
    absolute = app.env.data_dir / "models" / app.db.scalar("SELECT path FROM model_run")
    app.db.execute("UPDATE model_run SET path = ?", (str(absolute),))
    assert load_latest(app) is not None


def test_training_waits_for_enough_data(app):
    assert train_and_save(app) is None
