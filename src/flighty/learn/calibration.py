"""Backtest of the drop signal against the price histories that Google gives per trip.

A model fitted on the older prices judges each held-out day of a history, and the days that follow
show whether the fare did drop.
"""

import json
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from flighty.app import App
from flighty.clock import SECONDS_PER_DAY, now
from flighty.db import Database, named, upsert_into
from flighty.db.rows import VerdictRate
from flighty.learn.booking_window import (
    DROP_HORIZONS_DAYS,
    DROP_SHARE,
    Offer,
    drop_chances,
    verdict_of,
)
from flighty.learn.features import route_levels, training_set
from flighty.learn.model import MIN_TRAINING_ROWS, TimingModel, fit
from flighty.trip import Trip

HELD_OUT_DAYS = 30
DROP_WINDOW_S = max(DROP_HORIZONS_DAYS) * SECONDS_PER_DAY
STORE_RATE = upsert_into(VerdictRate.TABLE, VerdictRate.column_names(), key=("run_id", "verdict"))
PricePoint = tuple[int, float]


@dataclass(frozen=True)
class Case:
    """A held-out price with what the same trip cost over the two weeks that followed."""

    offer: Offer
    lowest_after: float

    @property
    def dropped(self) -> bool:
        return self.lowest_after <= self.offer.price * (1 - DROP_SHARE)


def calibrate_latest(app: App) -> list[VerdictRate]:
    """Stores, for the newest model, how often each verdict was followed by a drop in backtest."""
    run_id = app.db.scalar("SELECT MAX(id) FROM model_run")
    t_held_out = now() - HELD_OUT_DAYS * SECONDS_PER_DAY
    cases = _cases(app, t_held_out)
    model = _model_of_older_prices(app, t_held_out)
    if run_id is None or model is None or not cases:
        return []
    chances = drop_chances(app, model, [case.offer for case in cases])
    verdicts = [verdict_of(chance) for chance in chances]
    signals = Counter(verdicts)
    drops = Counter(verdict for verdict, case in zip(verdicts, cases, strict=True) if case.dropped)
    rates = [VerdictRate(run_id, verdict, signals[verdict], drops[verdict]) for verdict in signals]
    app.db.executemany(STORE_RATE, [named(rate) for rate in rates])
    return rates


def hit_rates(db: Database, run_id: int | None) -> dict[str, VerdictRate]:
    """The backtested rates of a model by verdict. A model never backtested has none."""
    stored = db.select(
        VerdictRate,
        f"SELECT {VerdictRate.columns()} FROM drop_calibration WHERE run_id = ?",
        (run_id,),
    )
    return {rate.verdict: rate for rate in stored}


def _model_of_older_prices(app: App, t_held_out: int) -> TimingModel | None:
    features, targets, times = training_set(app)
    is_older = times < t_held_out
    if is_older.sum() < MIN_TRAINING_ROWS:
        return None
    return TimingModel(fit(features[is_older], targets[is_older]))


def _cases(app: App, t_held_out: int) -> list[Case]:
    levels = route_levels(app)
    histories = app.db.query(
        "SELECT origin, destination, depart_date, return_date, points FROM fare_history"
    )
    cases: list[Case] = []
    for history in histories:
        trip = _trip(history)
        level = levels.get((trip.origin, trip.destination, trip.kind))
        if level is not None and trip.origin in app.index and trip.destination in app.index:
            cases += _trip_cases(trip, level, json.loads(history["points"]), t_held_out)
    return cases


def _trip_cases(trip: Trip, level: float, points: list[PricePoint], t_held_out: int) -> list[Case]:
    """One case per held-out point whose two weeks afterwards lie inside the history."""
    priced = [(at, price) for at, price in points if price > 0]
    t_history_ends = max((at for at, _ in priced), default=0)
    cases = []
    for at, price in priced:
        after = [later for t_later, later in priced if at < t_later <= at + DROP_WINDOW_S]
        if at >= t_held_out and at + DROP_WINDOW_S <= t_history_ends and after:
            seen_day = datetime.fromtimestamp(at).date()
            cases.append(Case(Offer(trip, None, price, seen_day, level), min(after)))
    return cases


def _trip(row: sqlite3.Row) -> Trip:
    return Trip(row["origin"], row["destination"], row["depart_date"], row["return_date"])
