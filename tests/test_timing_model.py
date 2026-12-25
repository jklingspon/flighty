import math
import random
import shutil
from dataclasses import replace
from datetime import date, timedelta
from operator import attrgetter

from factories import stored_fare
from flighty.clock import now, today
from flighty.db.rows import Fare
from flighty.learn.booking_window import booking_curve, drop_probability
from flighty.learn.model import load_latest, train_and_save

ROUTE_LEVEL = 600.0
CHEAPEST_LEAD = 60
OBSERVATIONS = 4000


def synthetic_price(lead_days: int, rng: random.Random) -> float:
    """Cheapest near 60 days out, dearer both close in and far out."""
    penalty = 0.35 * abs(math.log(lead_days / CHEAPEST_LEAD))
    return ROUTE_LEVEL * math.exp(penalty + rng.gauss(0, 0.04))


def seed_observations(app) -> None:
    rng = random.Random(7)
    rows = []
    for _ in range(OBSERVATIONS):
        lead = rng.randint(3, 300)
        seen_day = today() - timedelta(days=rng.randint(0, 90))
        depart = seen_day + timedelta(days=lead)
        seen_at = now() - (today() - seen_day).days * 86400
        price = synthetic_price(lead, rng)
        rows.append({"seen_at": seen_at, "depart_date": depart.isoformat(), "price": price})
    app.db.executemany(
        "INSERT INTO observation(seen_at, source, origin, destination, depart_date, price, stops) "
        "VALUES (:seen_at, 'google', 'SAN', 'NRT', :depart_date, :price, 1)",
        rows,
    )
    app.db.execute(
        "INSERT INTO route_stat VALUES ('SAN', 'NRT', 'ow', ?, ?, 0.1, 400, ?)",
        (OBSERVATIONS, math.log(ROUTE_LEVEL), now()),
    )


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
    overpriced_early = drop_probability(app, model, fare_departing_in(75, 900.0), level)
    fair_at_the_low = drop_probability(app, model, fare_departing_in(55, 600.0), level)
    assert overpriced_early.verdict == "wait"
    assert fair_at_the_low.verdict == "buy"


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
