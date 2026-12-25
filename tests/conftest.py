from pathlib import Path

import pytest

from flighty.alerts.alerter import Alerter
from flighty.analysis.baseline import Scorer
from flighty.analysis.deals import DealBook
from flighty.app import App
from flighty.config import Env, Settings
from flighty.db import insert_into, named, open_database
from flighty.events import EventBus
from flighty.geo import Airport, AirportIndex
from flighty.providers.throttle import Throttle

AIRPORTS = [
    ("SAN", "San Diego Intl", "San Diego", "US", "United States", "NA", 32.73, -117.19, "large"),
    (
        "LAX",
        "Los Angeles Intl",
        "Los Angeles",
        "US",
        "United States",
        "NA",
        33.94,
        -118.41,
        "large",
    ),
    ("SEA", "Seattle Tacoma", "Seattle", "US", "United States", "NA", 47.45, -122.31, "large"),
    ("PDX", "Portland Intl", "Portland", "US", "United States", "NA", 45.59, -122.60, "large"),
    ("NRT", "Narita", "Tokyo", "JP", "Japan", "AS", 35.76, 140.39, "large"),
    ("KIX", "Kansai", "Osaka", "JP", "Japan", "AS", 34.43, 135.24, "large"),
    ("OKD", "Okadama", "Sapporo", "JP", "Japan", "AS", 43.12, 141.38, "medium"),
    ("CDG", "Charles de Gaulle", "Paris", "FR", "France", "EU", 49.01, 2.55, "large"),
]


@pytest.fixture
def app(tmp_path: Path) -> App:
    db = open_database(tmp_path / "test.sqlite")
    store_airport = insert_into(Airport.TABLE, Airport.column_names())
    db.executemany(store_airport, [named(Airport(*airport)) for airport in AIRPORTS])
    env = Env(tmp_path, "127.0.0.1", 0, "", "", tmp_path / "web")
    settings = Settings(db)
    index = AirportIndex.load(db)
    scorer = Scorer(db, index)
    return App(
        env=env,
        db=db,
        settings=settings,
        index=index,
        scorer=scorer,
        deals=DealBook(db, settings, scorer),
        events=EventBus(),
        alerter=Alerter(db, settings, index, ""),
        google=None,
        skiplagged=None,
        kiwi=None,
        travelpayouts=None,
        throttles={
            "google": Throttle(0.0),
            "google-explore": Throttle(0.0),
            "skiplagged": Throttle(0.0),
            "kiwi": Throttle(0.0),
        },
        currency="USD",
    )
