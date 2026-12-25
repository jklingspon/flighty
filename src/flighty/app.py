"""Wires the long-lived objects of one flighty process."""

from dataclasses import dataclass

from flighty.alerts.alerter import Alerter
from flighty.analysis.baseline import Scorer
from flighty.analysis.deals import DealBook
from flighty.config import Env, Settings
from flighty.db import Database, open_database
from flighty.events import EventBus
from flighty.geo import AirportIndex
from flighty.geo.groups import seed_default_groups
from flighty.geo.importer import import_reference_data
from flighty.providers.google import GoogleFlights
from flighty.providers.kiwi import Kiwi
from flighty.providers.skiplagged import Skiplagged
from flighty.providers.throttle import Throttle
from flighty.providers.travelpayouts import Travelpayouts

SKIPLAGGED_INTERVAL_S = 20.0
EXPLORE_INTERVAL_S = 20.0
KIWI_INTERVAL_S = 20.0
EXPLORE_REST_S = 5.0
TRAVELPAYOUTS_INTERVAL_S = 2.0


@dataclass
class App:
    env: Env
    db: Database
    settings: Settings
    index: AirportIndex
    scorer: Scorer
    deals: DealBook
    events: EventBus
    alerter: Alerter
    google: GoogleFlights
    skiplagged: Skiplagged
    kiwi: Kiwi
    travelpayouts: Travelpayouts
    throttles: dict[str, Throttle]
    currency: str


def build_app(env: Env) -> App:
    db = open_database(env.db_path)
    _ensure_reference_data(db, env)
    settings = Settings(db)
    index = AirportIndex.load(db)
    scorer = Scorer(db, index)
    currency = settings.get("currency")
    return App(
        env=env,
        db=db,
        settings=settings,
        index=index,
        scorer=scorer,
        deals=DealBook(db, settings, scorer),
        events=EventBus(),
        alerter=Alerter(db, settings, index, env.discord_webhook_url),
        google=GoogleFlights(currency),
        skiplagged=Skiplagged(),
        kiwi=Kiwi(currency),
        travelpayouts=Travelpayouts(env.travelpayouts_token, currency),
        throttles={
            "google": Throttle(settings.get("scan.min_interval_s")),
            "google-explore": Throttle(EXPLORE_INTERVAL_S, EXPLORE_REST_S),
            "skiplagged": Throttle(SKIPLAGGED_INTERVAL_S),
            "kiwi": Throttle(KIWI_INTERVAL_S),
            "travelpayouts": Throttle(TRAVELPAYOUTS_INTERVAL_S),
        },
        currency=currency,
    )


def _ensure_reference_data(db: Database, env: Env) -> None:
    if not db.scalar("SELECT COUNT(*) FROM airport"):
        import_reference_data(db, env.data_dir / "ref")
    seed_default_groups(db)
