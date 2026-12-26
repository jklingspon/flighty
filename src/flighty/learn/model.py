"""Quantile gradient boosting for fare timing, trained on flighty's own observations."""

import logging
from dataclasses import dataclass
from pathlib import Path
from zlib import crc32

import lightgbm as lgb
import numpy as np

from flighty.app import App
from flighty.clock import now
from flighty.db import insert_into, named
from flighty.db.rows import ModelRun
from flighty.learn.features import (
    CATEGORICAL_FEATURES,
    FEATURE_NAMES,
    PriceSample,
    TrainingSet,
    levels_of,
    price_samples,
    route_levels,
    training_set,
)
from flighty.trip import Trip

logger = logging.getLogger(__name__)
QUANTILES = (0.1, 0.5, 0.9)
MEDIAN = 0.5
MIN_TRAINING_ROWS = 3000
VALIDATION_SHARE = 0.2
TEST_TRIP_FOLDS = 5
BOOSTING_ROUNDS = 300
BOOSTER_PARAMS = {
    "objective": "quantile",
    "learning_rate": 0.05,
    "num_leaves": 31,
    "min_data_in_leaf": 40,
    "feature_fraction": 0.9,
    "num_threads": 4,
    "verbose": -1,
}
STORE_RUN = insert_into(ModelRun.TABLE, ("trained_at", "rows", "mae_model", "mae_baseline", "path"))


@dataclass(frozen=True)
class TrainingReport:
    rows: int
    mae_model: float
    mae_baseline: float


@dataclass(frozen=True)
class HeldOutErrors:
    """Mean absolute error of the median on held-out rows, beside that of the route level."""

    model: float
    baseline: float


NOT_MEASURED = HeldOutErrors(model=0.0, baseline=0.0)


@dataclass
class TimingModel:
    boosters: dict[float, lgb.Booster]
    run_id: int | None = None

    def quantiles(self, features: list[list[float]]) -> np.ndarray:
        """Relative log price at the 10th, 50th and 90th percentile, one row per input."""
        matrix = np.array(features, dtype=float)
        columns = [self.boosters[quantile].predict(matrix) for quantile in QUANTILES]
        return np.sort(np.column_stack(columns), axis=1)


def train_and_save(app: App) -> TrainingReport | None:
    samples = price_samples(app)
    known = training_set(app, samples, route_levels(app))
    if len(known) < MIN_TRAINING_ROWS:
        logger.info("timing model needs %d rows, has %d", MIN_TRAINING_ROWS, len(known))
        return None
    directory = _save(app, fit(known))
    errors = _held_out_errors(app, samples)
    report = TrainingReport(len(known), errors.model, errors.baseline)
    app.db.execute(STORE_RUN, named(report) | {"trained_at": now(), "path": directory.name})
    return report


def _held_out_errors(app: App, samples: list[PriceSample]) -> HeldOutErrors:
    """Fits the median on older prices and measures it on newer prices of other trips.

    The usual price of each route comes from the older prices as well.
    """
    split = int(len(samples) * (1 - VALIDATION_SHARE))
    older = [sample for sample in samples[:split] if not _is_test_trip(sample.trip)]
    newer = [sample for sample in samples[split:] if _is_test_trip(sample.trip)]
    levels = levels_of(older)
    test = training_set(app, newer, levels)
    if not len(test):
        return NOT_MEASURED
    median = _fit_quantile(training_set(app, older, levels), MEDIAN)
    predicted = median.predict(test.features)
    return HeldOutErrors(
        model=float(np.mean(np.abs(predicted - test.targets))),
        baseline=float(np.mean(np.abs(test.targets))),
    )


def _is_test_trip(trip: Trip) -> bool:
    return crc32(repr(trip).encode()) % TEST_TRIP_FOLDS == 0


def load_latest(app: App) -> TimingModel | None:
    """The newest model, withheld while it predicts worse than the route median alone."""
    run = app.db.select_one(
        ModelRun, f"SELECT {ModelRun.columns()} FROM model_run ORDER BY id DESC LIMIT 1"
    )
    if run is None or run.mae_model >= run.mae_baseline:
        return None
    directory = _models_dir(app) / Path(run.path).name
    if not directory.exists():
        return None
    boosters = {
        quantile: lgb.Booster(model_file=str(directory / _filename(quantile)))
        for quantile in QUANTILES
    }
    return TimingModel(boosters, run.id)


def fit(known: TrainingSet) -> dict[float, lgb.Booster]:
    return {quantile: _fit_quantile(known, quantile) for quantile in QUANTILES}


def _fit_quantile(known: TrainingSet, quantile: float) -> lgb.Booster:
    dataset = lgb.Dataset(
        known.features,
        label=known.targets,
        feature_name=FEATURE_NAMES,
        categorical_feature=CATEGORICAL_FEATURES,
        free_raw_data=False,
    )
    return lgb.train({**BOOSTER_PARAMS, "alpha": quantile}, dataset, BOOSTING_ROUNDS)


def _save(app: App, boosters: dict[float, lgb.Booster]) -> Path:
    directory = _models_dir(app) / f"timing-{now()}"
    directory.mkdir(parents=True, exist_ok=True)
    for quantile, booster in boosters.items():
        booster.save_model(str(directory / _filename(quantile)))
    return directory


def _models_dir(app: App) -> Path:
    return app.env.data_dir / "models"


def _filename(quantile: float) -> str:
    return f"q{int(quantile * 100):02d}.txt"
