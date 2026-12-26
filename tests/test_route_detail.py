import math

import numpy as np
import pytest

from flighty.analysis.insight import store_insight
from flighty.api import route_detail as route_page
from flighty.api.route_detail import route_detail
from flighty.clock import days_from_today
from flighty.db import insert_into, named
from flighty.db.rows import VerdictRate
from flighty.learn.features import MIN_ROUTE_HISTORY
from flighty.providers import PriceInsight, Quote
from flighty.scan.ingest import ingest_quotes

LOW, TYPICAL, HIGH = -0.2, 0.0, 0.2
DEPART = days_from_today(90).isoformat()
BACK = days_from_today(97).isoformat()
MODEL_RUN = 7
DAILY_PRICES = ((1792911600, 920.0), (1792998000, 918.0))


class FlatModel:
    """Predicts the route's usual price at every lead time."""

    run_id = MODEL_RUN

    def quantiles(self, features: list[list[float]]) -> np.ndarray:
        return np.array([[LOW, TYPICAL, HIGH] for _ in features])


def one_way(price: float, depart: str = DEPART) -> Quote:
    return Quote("SAN", "NRT", depart, "", price, 1, "NH", 700, "", "google")


def round_trip(price: float, back: str = BACK) -> Quote:
    return Quote("SAN", "NRT", DEPART, back, price, 1, "NH", 700, "", "google")


def trained_model(app) -> FlatModel:
    return FlatModel()


@pytest.fixture
def modelled(app, monkeypatch):
    monkeypatch.setattr(route_page, "load_latest", trained_model)
    return app


def know_well(app, quotes: list[Quote]) -> None:
    """Stores the quotes as if each kind of trip had been seen often enough for a usual price."""
    ingest_quotes(app, quotes)
    app.db.execute("UPDATE route_stat SET n = ?", (MIN_ROUTE_HISTORY,))


def test_without_a_trained_model_the_page_says_timing_is_unavailable(app):
    ingest_quotes(app, [one_way(500.0)])
    timing = route_detail(app, "SAN", "NRT").timing
    assert timing.model_dump(exclude_unset=True) == {"available": False}


def test_the_cheapest_fare_of_each_kind_gets_a_curve(modelled):
    later = days_from_today(120).isoformat()
    know_well(modelled, [one_way(500.0), one_way(450.0, later), round_trip(900.0)])
    timing = route_detail(modelled, "SAN", "NRT").timing
    assert timing.available
    assert (timing.ow.fare.price, timing.rt.fare.price) == (450.0, 900.0)
    assert timing.ow.curve.points[0].lead_days == 120
    assert timing.rt.curve.points


def test_the_curve_is_centred_on_the_usual_price_of_the_route(modelled):
    know_well(modelled, [one_way(500.0)])
    detail = route_detail(modelled, "SAN", "NRT")
    usual = detail.stats["ow"].median
    for point in detail.timing.ow.curve.points:
        assert math.isclose(point.typical, usual)
        assert point.low < point.typical < point.high


def test_the_signal_needs_a_backtest_of_the_model_shown(modelled):
    know_well(modelled, [one_way(450.0)])
    assert route_detail(modelled, "SAN", "NRT").timing.ow.signal is None
    rates = [VerdictRate(MODEL_RUN, verdict, 50, 10) for verdict in ("buy", "hold", "wait")]
    store = insert_into(VerdictRate.TABLE, VerdictRate.column_names())
    modelled.db.executemany(store, [named(rate) for rate in rates])
    signal = route_detail(modelled, "SAN", "NRT").timing.ow.signal
    assert (signal.verdict, signal.drop_rate, signal.backtested) == ("buy", 0.2, 50)


def test_a_route_seen_a_few_times_has_no_timing(modelled):
    ingest_quotes(modelled, [one_way(450.0)])
    assert route_detail(modelled, "SAN", "NRT").timing.ow is None


def test_a_kind_without_fares_has_no_timing(modelled):
    know_well(modelled, [one_way(500.0)])
    timing = route_detail(modelled, "SAN", "NRT").timing
    assert set(timing.model_dump(exclude_unset=True)) == {"available", "ow"}


def test_the_price_history_is_that_of_the_cheapest_trip_google_has_one_for(app):
    cheapest_without_history = round_trip(880.0)
    dearer = round_trip(994.0, back=days_from_today(100).isoformat())
    ingest_quotes(app, [cheapest_without_history, dearer])
    store_insight(app.db, dearer, PriceInsight(994.0, 780.0, 1500.0, DAILY_PRICES))
    history = route_detail(app, "SAN", "NRT").trip_history
    assert history.fare.price == 994.0
    assert [(point.at, point.price) for point in history.points] == list(DAILY_PRICES)


def test_a_route_nobody_has_searched_is_an_empty_page(app):
    detail = route_detail(app, "SEA", "CDG")
    assert (detail.round_trips, detail.one_ways, detail.flights, detail.history) == ([], [], [], [])
    assert detail.trip_history is None
    assert detail.stats == {}
    assert detail.distance_km > 7000
