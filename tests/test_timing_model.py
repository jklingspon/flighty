import math
import shutil
from dataclasses import replace
from datetime import date, timedelta
from functools import partial
from operator import attrgetter

from factories import stored_fare
from flighty.clock import now, today
from flighty.db.rows import Fare, VerdictRate
from flighty.learn.booking_window import (
    BestWindow,
    CurvePoint,
    DropSignal,
    Offer,
    _best_window,
    booking_curve,
    drop_chances,
    drop_signal,
    verdict_of,
)
from flighty.learn.model import load_latest, train_and_save
from timing_data import ROUTE_LEVEL, know_level, seed_observations


def fare_departing_in(days: int, price: float) -> Fare:
    depart = (date.today() + timedelta(days=days)).isoformat()
    return stored_fare(depart_date=depart, price=price)


def offer(fare: Fare) -> Offer:
    return Offer(fare.trip, fare.stops, fare.price, today(), math.log(ROUTE_LEVEL))


def test_model_recovers_a_known_lead_time_curve(app):
    seed_observations(app)
    report = train_and_save(app)
    assert report.mae_model < report.mae_baseline * 0.5
    model = load_latest(app)
    curve = booking_curve(app, model, fare_departing_in(280, 900.0), math.log(ROUTE_LEVEL))
    best = min(curve.points, key=attrgetter("typical"))
    assert 35 <= best.lead_days <= 90
    assert curve.best_window.from_lead_days >= curve.best_window.to_lead_days


def test_the_chance_of_a_drop_follows_the_curve(app):
    seed_observations(app)
    train_and_save(app)
    overpriced, fair = fare_departing_in(75, 900.0), fare_departing_in(55, 600.0)
    leaving_tomorrow = fare_departing_in(1, 900.0)
    offers = [offer(fare) for fare in (overpriced, fair, leaving_tomorrow)]
    chances = drop_chances(app, load_latest(app), offers)
    assert [verdict_of(chance) for chance in chances] == ["wait", "buy", "buy"]
    assert chances[-1] == 0


def test_the_advice_is_what_happened_to_similar_fares_in_backtest(app):
    seed_observations(app)
    train_and_save(app)
    overpriced, level = fare_departing_in(75, 900.0), math.log(ROUTE_LEVEL)
    signal_for = partial(drop_signal, app, load_latest(app), overpriced, level)
    seldom_fell = {"wait": VerdictRate(run_id=1, verdict="wait", signals=40, drops=8)}
    assert signal_for(seldom_fell) == DropSignal("buy", drop_rate=0.2, backtested=40)
    too_few = {"wait": VerdictRate(run_id=1, verdict="wait", signals=29, drops=29)}
    assert signal_for(too_few) is None
    assert signal_for({}) is None


def test_the_best_window_leaves_out_a_second_cheap_week_far_away():
    prices = {84: 400.0, 77: 405.0, 70: 500.0, 14: 520.0, 7: 402.0}
    points = [CurvePoint(lead, price, price, price) for lead, price in prices.items()]
    assert _best_window(points) == BestWindow(from_lead_days=84, to_lead_days=77)


def test_the_error_is_measured_on_trips_the_model_has_not_seen(app):
    rows = [
        {"seen_at": now() - day * 60, "price": 500.0 + day % 3, "depart_date": "2099-03-06"}
        for day in range(4000)
    ]
    app.db.executemany(
        "INSERT INTO observation(seen_at, source, origin, destination, depart_date, price) "
        "VALUES (:seen_at, 'google', 'SAN', 'NRT', :depart_date, :price)",
        rows,
    )
    know_level(app)
    report = train_and_save(app)
    assert (report.mae_model, report.mae_baseline) == (0.0, 0.0)
    assert load_latest(app) is None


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
