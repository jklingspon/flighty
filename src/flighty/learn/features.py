"""Feature rows for the timing model. Its target is the log price relative to the route's median."""

import json
import math
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from operator import attrgetter

import numpy as np

from flighty.app import App
from flighty.geo import CONTINENT_NAMES, log_km
from flighty.providers import HORIZON_SOURCE
from flighty.trip import Trip

FEATURE_NAMES = [
    "lead_days",
    "depart_weekday",
    "depart_month",
    "nights",
    "is_round_trip",
    "stops",
    "log_km",
    "destination_continent",
]
CATEGORICAL_FEATURES = ["destination_continent"]
CONTINENT_INDEX = {code: position for position, code in enumerate(sorted(CONTINENT_NAMES))}
UNKNOWN_STOPS = -1
MIN_ROUTE_HISTORY = 5
Route = tuple[str, str, str]


@dataclass(frozen=True)
class PriceSample:
    """What a trip cost at one moment, as flighty or Google saw it."""

    trip: Trip
    stops: int | None
    price: float
    seen_at: int


def feature_row(app: App, trip: Trip, stops: int | None, seen_day: date) -> list[float] | None:
    km = app.index.distance_km(trip.origin, trip.destination)
    destination = app.index.get(trip.destination)
    if km is None or destination is None:
        return None
    depart = date.fromisoformat(trip.depart_date)
    nights = trip.nights or 0
    return [
        (depart - seen_day).days,
        depart.weekday(),
        depart.month,
        nights,
        float(nights > 0),
        UNKNOWN_STOPS if stops is None else stops,
        log_km(km),
        CONTINENT_INDEX[destination.continent],
    ]


def training_set(app: App) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Features, targets and observation times, ordered by time."""
    levels = route_levels(app)
    samples = sorted(_observed_prices(app) + _google_history_prices(app), key=attrgetter("seen_at"))
    features, targets, times = [], [], []
    for sample in samples:
        trip = sample.trip
        level = levels.get((trip.origin, trip.destination, trip.kind))
        seen_day = datetime.fromtimestamp(sample.seen_at).date()
        vector = feature_row(app, trip, sample.stops, seen_day) if level is not None else None
        if vector is None:
            continue
        features.append(vector)
        targets.append(math.log(sample.price) - level)
        times.append(sample.seen_at)
    return np.array(features, dtype=float), np.array(targets), np.array(times)


def route_levels(app: App) -> dict[Route, float]:
    """Usual log price per route, from own observations where there are enough."""
    levels = _google_levels(app)
    rows = app.db.query(
        "SELECT origin, destination, kind, median_log FROM route_stat WHERE n >= ?",
        (MIN_ROUTE_HISTORY,),
    )
    levels.update(
        {(row["origin"], row["destination"], row["kind"]): row["median_log"] for row in rows}
    )
    return levels


def _google_levels(app: App) -> dict[Route, float]:
    rows = app.db.query(
        "SELECT origin, destination, kind, typical_low, typical_high FROM route_insight"
    )
    return {(row["origin"], row["destination"], row["kind"]): _log_midpoint(row) for row in rows}


def _log_midpoint(insight: sqlite3.Row) -> float:
    return (math.log(insight["typical_low"]) + math.log(insight["typical_high"])) / 2


def _observed_prices(app: App) -> list[PriceSample]:
    rows = app.db.query(
        "SELECT seen_at, origin, destination, depart_date, return_date, price, stops "
        "FROM observation WHERE source != ?",
        (HORIZON_SOURCE,),
    )
    return [PriceSample(_trip(row), row["stops"], row["price"], row["seen_at"]) for row in rows]


def _google_history_prices(app: App) -> list[PriceSample]:
    histories = app.db.query(
        "SELECT origin, destination, depart_date, return_date, points FROM fare_history"
    )
    samples = []
    for history in histories:
        trip = _trip(history)
        points = json.loads(history["points"])
        samples += [PriceSample(trip, None, price, at) for at, price in points if price > 0]
    return samples


def _trip(row: sqlite3.Row) -> Trip:
    return Trip(row["origin"], row["destination"], row["depart_date"], row["return_date"])
