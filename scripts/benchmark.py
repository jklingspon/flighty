"""Fills a temporary database with a realistic volume and times ingest and the read endpoints."""

import argparse
import itertools
import json
import random
import statistics
import string
import tempfile
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import date, timedelta
from functools import partial
from pathlib import Path

from fastapi.testclient import TestClient

from flighty.alerts.alerter import Alerter
from flighty.analysis.baseline import Scorer
from flighty.analysis.deals import DealBook
from flighty.api.server import create_api
from flighty.app import App
from flighty.config import Env, Settings
from flighty.db import Database, insert_into, named, open_database
from flighty.db.rows import HuntCell
from flighty.events import EventBus
from flighty.geo import Airport, AirportIndex
from flighty.geo.groups import seed_default_groups
from flighty.providers import Quote, SearchRequest
from flighty.scan import jobs
from flighty.scan.ingest import ingest_quotes
from flighty.scan.probe import LOG_PROBE

SEED = 20240229
HOME_AIRPORTS = ("SAN", "SNA", "LAX", "TIJ")
HOME_POSITION = (33.0, -117.5)
DESTINATION_COUNTRIES = (("JP", "Japan", "AS", 36.0, 138.0), ("FR", "France", "EU", 46.0, 2.0))
DESTINATIONS_PER_COUNTRY = 60
QUOTES_PER_SEARCH = 40
HORIZON_DAYS = 300
STAY_NIGHTS = 7
USUAL_ONE_WAY_USD = 450.0
ROUND_TRIP_MULTIPLE = 1.7
PRICE_SPREAD = 0.25
QUEUED_JOBS = 20000
LOGGED_PROBES = 20000
WATCH_RULES = 5
HUNT_CELLS_PER_RULE = 200
REQUESTS_PER_ENDPOINT = 15
STORE_CELL = insert_into(HuntCell.TABLE, HuntCell.column_names())
STORE_MATCH = insert_into(
    "rule_match",
    ("rule_id", "origin", "destination", "depart_date", "return_date", "price", "found_at"),
)
ENDPOINTS = (
    "/api/overview",
    "/api/deals",
    "/api/radar",
    "/api/radar?kind=ow",
    "/api/best-now",
    "/api/throwaways",
    "/api/hunts",
    "/api/rules/matches",
    "/api/system",
)


class IdleScanner:
    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def arm_count(self) -> int:
        return 0


def main() -> None:
    arguments = _parser().parse_args()
    random.seed(SEED)
    with tempfile.TemporaryDirectory() as directory:
        app = _build_app(Path(directory))
        searches = [_search(app.index) for _ in range(arguments.searches)]
        _report("ingest, per search of 40 quotes", _t_each(app, searches))
        _queue_jobs(app.db)
        _log_probes(app.db)
        _watch_rules(app.db)
        _report("next job of 20000 queued", _t_repeated(partial(jobs.next_search_job, app.db)))
        _report("one setting", _t_repeated(partial(app.settings.get, "trip.max_stops")))
        _measure_endpoints(app)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--searches", type=int, default=1000)
    return parser


def _build_app(directory: Path) -> App:
    db = open_database(directory / "benchmark.sqlite")
    store_airport = insert_into(Airport.TABLE, Airport.column_names())
    db.executemany(store_airport, [named(airport) for airport in _airports()])
    seed_default_groups(db)
    settings = Settings(db)
    index = AirportIndex.load(db)
    scorer = Scorer(db, index)
    return App(
        env=Env(directory, "127.0.0.1", 0, "", "", directory / "web"),
        db=db,
        settings=settings,
        index=index,
        scorer=scorer,
        deals=DealBook(db, settings, scorer),
        events=EventBus(),
        alerter=Alerter(db, settings, index, ""),
        google=None,
        skiplagged=None,
        travelpayouts=NoTravelpayouts(),
        throttles={},
        currency="USD",
    )


class NoTravelpayouts:
    configured = False


def _airports() -> list[Airport]:
    latitude, longitude = HOME_POSITION
    airports = [
        Airport(code, code, code, "US", "United States", "NA", latitude, longitude, "large")
        for code in HOME_AIRPORTS
    ]
    codes = ("".join(letters) for letters in itertools.product("XYZ", string.ascii_uppercase, "AB"))
    for country_code, country, continent, latitude, longitude in DESTINATION_COUNTRIES:
        for code in itertools.islice(codes, DESTINATIONS_PER_COUNTRY):
            position = (latitude + random.uniform(-4, 4), longitude + random.uniform(-4, 4))
            place = (country_code, country, continent, *position)
            airports.append(Airport(code, code, code, *place, "large"))
    return airports


def _search(index: AirportIndex) -> list[Quote]:
    """What one Explore request returns: one origin and date, many destinations."""
    origin = random.choice(HOME_AIRPORTS)
    depart = date.today() + timedelta(days=random.randint(7, HORIZON_DAYS))
    nights = random.choice((None, STAY_NIGHTS))
    away = [airport.iata for airport in index.all() if airport.iata not in HOME_AIRPORTS]
    return [
        _quote(origin, destination, depart, nights)
        for destination in random.sample(away, QUOTES_PER_SEARCH)
    ]


def _quote(origin: str, destination: str, depart: date, nights: int | None) -> Quote:
    usual = USUAL_ONE_WAY_USD * (1 if nights is None else ROUND_TRIP_MULTIPLE)
    price = round(usual * random.lognormvariate(0, PRICE_SPREAD), 2)
    back = "" if nights is None else (depart + timedelta(days=nights)).isoformat()
    return Quote(origin, destination, depart.isoformat(), back, price, 1, "NK", 700, "", "google")


def _queue_jobs(db: Database) -> None:
    request = SearchRequest(("SAN",), ("XAA",), date.today().isoformat(), "")
    payload = json.dumps(asdict(request))
    queued = [
        jobs.NewJob(jobs.SEARCH, payload, random.uniform(1, 10), f"sweep:{number % 50}", number)
        for number in range(QUEUED_JOBS)
    ]
    db.executemany(jobs.ENQUEUE, [asdict(job) for job in queued])


def _log_probes(db: Database) -> None:
    moment = int(time.time())
    probes = [_logged_probe(moment - number, number) for number in range(LOGGED_PROBES)]
    db.executemany(LOG_PROBE, probes)


def _logged_probe(at: int, number: int) -> dict[str, int | str | bool]:
    return {
        "at": at,
        "provider": "google",
        "kind": "search",
        "purpose": "scan",
        "label": "SAN>XAA",
        "ok": number % 7 > 0,
        "quotes": 3,
        "elapsed_ms": 900,
        "error": "",
    }


def _watch_rules(db: Database) -> None:
    """Rules with searched date pairs and matches, as the hunts of a few weeks leave them."""
    first_day = date.today() + timedelta(days=30)
    days = [
        (first_day + timedelta(days=offset)).isoformat() for offset in range(HUNT_CELLS_PER_RULE)
    ]
    for rule_id in range(1, WATCH_RULES + 1):
        db.execute(
            "INSERT INTO watch_rule(id, name, origins, destinations, max_price) "
            "VALUES (?, ?, 'LAX, SAN', 'Japan', 900)",
            (rule_id, f"rule {rule_id}"),
        )
        cells = [_searched_cell(rule_id, day) for day in days]
        db.executemany(STORE_CELL, [named(cell) for cell in cells])
        db.executemany(STORE_MATCH, [named(cell) | {"found_at": 0} for cell in cells])


def _searched_cell(rule_id: int, depart_date: str) -> HuntCell:
    price = random.uniform(300, 900)
    return HuntCell(
        rule_id=rule_id,
        depart_date=depart_date,
        return_date="",
        price=price,
        origin="LAX",
        destination="XAA",
        t_depart="",
        flight_numbers="",
        searched_at=0,
    )


def _t_each(app: App, searches: list[list[Quote]]) -> list[float]:
    return [_t_call(partial(ingest_quotes, app, quotes)) for quotes in searches]


def _t_repeated(call: Callable[[], object]) -> list[float]:
    return [_t_call(call) for _ in range(REQUESTS_PER_ENDPOINT)]


def _t_call(call: Callable[[], object]) -> float:
    started = time.perf_counter()
    call()
    return time.perf_counter() - started


def _measure_endpoints(app: App) -> None:
    client = TestClient(create_api(app, IdleScanner()))
    origin, destination = app.db.one("SELECT origin, destination FROM fare LIMIT 1")
    route = f"/api/route?origin={origin}&destination={destination}"
    for path in (*ENDPOINTS, route):
        _report(f"GET {path.split('=')[0]}", _t_repeated(partial(client.get, path)))


def _report(name: str, seconds: list[float]) -> None:
    median_ms = statistics.median(seconds) * 1000
    total_s = sum(seconds)
    print(f"{name:<34} median {median_ms:9.3f} ms   total {total_s:7.2f} s   n {len(seconds)}")


if __name__ == "__main__":
    main()
