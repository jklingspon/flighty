"""Backtest of the drop signal against the price histories that Google gives per trip.

A model fitted on the older prices judges one held-out day of each history, and the days that
follow show whether the fare did drop.
"""

import json
import sqlite3
from collections import Counter
from collections.abc import Mapping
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
from flighty.learn.features import Route, levels_of, price_samples, training_set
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
    older = [sample for sample in price_samples(app) if sample.seen_at < t_held_out]
    levels = levels_of(older)
    known = training_set(app, older, levels)
    cases = _cases(app, levels, t_held_out)
    if run_id is None or len(known) < MIN_TRAINING_ROWS or not cases:
        return []
    model = TimingModel(fit(known))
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


def _cases(app: App, levels: Mapping[Route, float], t_held_out: int) -> list[Case]:
    """At most one case per trip, since the prices of one trip on successive days are alike."""
    histories = app.db.query(
        "SELECT origin, destination, depart_date, return_date, points FROM fare_history"
    )
    cases: list[Case] = []
    for history in histories:
        trip = _trip(history)
        level = levels.get((trip.origin, trip.destination, trip.kind))
        if level is not None and trip.origin in app.index and trip.destination in app.index:
            cases += _trip_cases(trip, level, json.loads(history["points"]), t_held_out)[:1]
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
