"""Booking-window curves and buy or wait signals from the timing model."""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import takewhile
from statistics import NormalDist

import numpy as np

from flighty.app import App
from flighty.clock import today
from flighty.db.rows import Fare, VerdictRate
from flighty.learn.features import feature_row
from flighty.learn.model import TimingModel
from flighty.trip import Trip

CURVE_STEP_DAYS = 7
NEAR_BEST_SHARE = 0.03
DROP_SHARE = 0.10
DROP_HORIZONS_DAYS = (3, 7, 14)
DECILE_SPAN_IN_SIGMAS = 2.563
MIN_LOG_SIGMA = 0.02
WAIT_ABOVE = 0.5
BUY_BELOW = 0.25
MIN_BACKTESTED = 30


@dataclass(frozen=True)
class CurvePoint:
    lead_days: int
    low: float
    typical: float
    high: float


@dataclass(frozen=True)
class BestWindow:
    from_lead_days: int
    to_lead_days: int


@dataclass(frozen=True)
class BookingCurve:
    points: list[CurvePoint]
    best_window: BestWindow | None


@dataclass(frozen=True)
class DropSignal:
    """Advice from the share of similar fares that fell after the model judged them in backtest."""

    verdict: str
    drop_rate: float
    backtested: int


@dataclass(frozen=True)
class Offer:
    """A trip at a price on the day it was seen, with the usual log price of its route."""

    trip: Trip
    stops: int | None
    price: float
    seen_day: date
    level: float

    @property
    def lead_days(self) -> int:
        return (date.fromisoformat(self.trip.depart_date) - self.seen_day).days

    @property
    def drop_target(self) -> float:
        return math.log(self.price * (1 - DROP_SHARE)) - self.level


def booking_curve(app: App, model: TimingModel, fare: Fare, level: float) -> BookingCurve:
    """Expected price by days before departure for the fare's departure date."""
    depart_lead = _lead_days(fare)
    leads = list(range(depart_lead, 0, -CURVE_STEP_DAYS))
    if not leads:
        return BookingCurve(points=[], best_window=None)
    rows = [_row_at_lead(app, fare, lead) for lead in leads]
    quantiles = model.quantiles(rows)
    points = [
        CurvePoint(
            lead_days=lead,
            low=math.exp(level + low),
            typical=math.exp(level + typical),
            high=math.exp(level + high),
        )
        for lead, (low, typical, high) in zip(leads, quantiles, strict=True)
    ]
    return BookingCurve(points, _best_window(points))


def drop_signal(
    app: App, model: TimingModel, fare: Fare, level: float, hit_rates: Mapping[str, VerdictRate]
) -> DropSignal | None:
    """Whether to wait for a price 10 percent lower within two weeks.

    The chance the model gives is too sure of itself, so it only picks the group of backtested
    fares to compare with. A group that is too small gives no signal.
    """
    offer = Offer(fare.trip, fare.stops, fare.price, today(), level)
    (chance,) = drop_chances(app, model, [offer])
    measured = hit_rates.get(verdict_of(chance))
    if measured is None or measured.signals < MIN_BACKTESTED:
        return None
    return DropSignal(verdict_of(measured.rate), measured.rate, measured.signals)


def drop_chances(app: App, model: TimingModel, offers: list[Offer]) -> list[float]:
    """Each offer's highest chance of a drop over the horizons that end before it departs."""
    rows = []
    row_offers = []
    for offer in offers:
        horizons = [days for days in DROP_HORIZONS_DAYS if offer.lead_days - days > 0]
        days_ahead = [offer.seen_day + timedelta(days=days) for days in horizons]
        rows += [feature_row(app, offer.trip, offer.stops, day) for day in days_ahead]
        row_offers += [offer] * len(days_ahead)
    chances = dict.fromkeys(offers, 0.0)
    for offer, quantiles in zip(row_offers, _quantiles(model, rows), strict=True):
        chances[offer] = max(chances[offer], _chance_below(offer.drop_target, quantiles))
    return [chances[offer] for offer in offers]


def verdict_of(probability: float) -> str:
    if probability >= WAIT_ABOVE:
        return "wait"
    return "buy" if probability <= BUY_BELOW else "hold"


def _lead_days(fare: Fare) -> int:
    return (date.fromisoformat(fare.depart_date) - today()).days


def _row_at_lead(app: App, fare: Fare, lead: int) -> list[float]:
    seen_day = today() + timedelta(days=_lead_days(fare) - lead)
    return feature_row(app, fare.trip, fare.stops, seen_day)


def _chance_below(target: float, quantiles: np.ndarray) -> float:
    low, typical, high = quantiles
    sigma = max((high - low) / DECILE_SPAN_IN_SIGMAS, MIN_LOG_SIGMA)
    return NormalDist(typical, sigma).cdf(target)


def _quantiles(model: TimingModel, rows: list[list[float]]) -> list[np.ndarray]:
    return list(model.quantiles(rows)) if rows else []


def _best_window(points: list[CurvePoint]) -> BestWindow:
    """The unbroken run of near-lowest prices around the lowest one."""
    cheapest = min(range(len(points)), key=lambda position: points[position].typical)
    ceiling = points[cheapest].typical * (1 + NEAR_BEST_SHARE)
    before = takewhile(lambda point: point.typical <= ceiling, reversed(points[: cheapest + 1]))
    after = takewhile(lambda point: point.typical <= ceiling, points[cheapest:])
    *_, first = before
    *_, last = after
    return BestWindow(from_lead_days=first.lead_days, to_lead_days=last.lead_days)
