"""Command line entry point."""

import argparse
import logging
import sys
from collections.abc import Callable
from functools import partial

from flighty.alerts.alerter import ChannelCheck
from flighty.analysis.deal_outcomes import WINDOW_DAYS
from flighty.analysis.report import report_lines
from flighty.api.server import run_server
from flighty.app import App, build_app
from flighty.clock import days_from_today
from flighty.config import load_env
from flighty.db.rows import Fare
from flighty.geo.groups import load_groups
from flighty.learn.calibration import calibrate_latest
from flighty.learn.model import train_and_save
from flighty.providers import (
    AreaRequest,
    ExploreRequest,
    ProviderError,
    Quote,
    SearchRequest,
    cheapest,
)
from flighty.scan.arms import build_arms, pick_arm
from flighty.scan.scanner import Scanner

SAMPLE_LEAD_DAYS = 60
SAMPLE_NIGHTS = 7
DEFAULT_ORIGIN = "LAX"
BEST_FARES_PRINTED = 12


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    arguments = _parser().parse_args()
    commands = {
        "serve": run_server,
        "doctor": _doctor,
        "scan-once": partial(_scan_once, probes=arguments.probes),
        "train": _train,
        "alert-test": _alert_test,
        "report": partial(_report, days=arguments.days),
    }
    commands[arguments.command](build_app(load_env()))


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="flighty")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve", help="run the scanner and the web interface")
    commands.add_parser("doctor", help="make one live call per provider")
    scan_once = commands.add_parser("scan-once", help="run a few scan arms and print the outcome")
    scan_once.add_argument("--probes", type=int, default=6)
    commands.add_parser("train", help="train the timing model now")
    commands.add_parser("alert-test", help="send a test message through each alert channel")
    report = commands.add_parser("report", help="print false alarms, recall and refusals")
    report.add_argument("--days", type=int, default=WINDOW_DAYS)
    parser.set_defaults(probes=0, days=WINDOW_DAYS)
    return parser


def _doctor(app: App) -> None:
    origin = _first_origin(app)
    depart = days_from_today(SAMPLE_LEAD_DAYS).isoformat()
    back = days_from_today(SAMPLE_LEAD_DAYS + SAMPLE_NIGHTS).isoformat()

    def skiplagged_anywhere() -> list[Quote]:
        return app.skiplagged.anywhere(origin, depart).quotes

    def skiplagged_search() -> list[Quote]:
        return app.skiplagged.search(origin, "SEA", depart).quotes

    explore = ExploreRequest(origin, "anywhere", depart)
    search = SearchRequest((origin,), ("NRT",), depart, back)
    japan = AreaRequest(origin, "JP", depart, back)
    checks = {
        "google explore": partial(app.google.explore, explore),
        "google search": partial(app.google.search, search),
        "skiplagged anywhere": skiplagged_anywhere,
        "skiplagged search": skiplagged_search,
        "kiwi": partial(app.kiwi.cheapest_dates, japan),
    }
    if app.travelpayouts.configured:
        checks["travelpayouts"] = partial(app.travelpayouts.latest, origin, one_way=True)
    for name, check in checks.items():
        _report_check(name, check)


def _report_check(name: str, check: Callable[[], list[Quote]]) -> None:
    try:
        quotes = check()
    except ProviderError as error:
        print(f"FAIL {name}: {error}")
        return
    print(f"ok   {name}: {len(quotes)} quotes, cheapest {cheapest(quotes)}")


def _scan_once(app: App, probes: int) -> None:
    scanner = Scanner(app)
    arms = build_arms(load_groups(app.db, app.index), app.settings)
    google_arms = [arm for arm in arms if arm.lane == "google"]
    print(f"{len(arms)} arms, {len(google_arms)} on the google lane")
    for _ in range(probes):
        arm = pick_arm(app.db, google_arms, app.settings.get("scan.arm_max_age_h"))
        report = scanner.run_arm(arm)
        outcome = "failed" if report is None else f"{report.quotes} quotes, {report.new_lows} lows"
        print(f"{arm.id}: {outcome}")
    _print_best_fares(app)


def _print_best_fares(app: App) -> None:
    fares = app.db.select(
        Fare, f"SELECT {Fare.columns()} FROM fare ORDER BY z LIMIT ?", (BEST_FARES_PRINTED,)
    )
    for fare in fares:
        dates = " to ".join(filter(None, [fare.depart_date, fare.return_date]))
        print(f"{fare.origin}-{fare.destination} {dates}: {fare.price:.0f}, z {fare.z:.2f}")


def _train(app: App) -> None:
    report = train_and_save(app)
    if report is None:
        print("too few observations to train on")
        return
    print(f"{report.rows} rows, error {report.mae_model:.4f}, baseline {report.mae_baseline:.4f}")
    for rate in calibrate_latest(app):
        print(f"{rate.verdict}: {rate.drops} of {rate.signals} backtested fares dropped")


def _alert_test(app: App) -> None:
    """Exits with 1 when a configured channel did not take its test message."""
    checks = app.alerter.send_test_messages()
    for check in checks:
        print(_channel_line(check))
    if any(check.failure for check in checks):
        sys.exit(1)


def _channel_line(check: ChannelCheck) -> str:
    if not check.configured:
        return f"skip {check.channel}: not configured"
    if check.failure:
        return f"FAIL {check.channel}: {check.failure}"
    return f"ok   {check.channel}: delivered"


def _report(app: App, days: int) -> None:
    for line in report_lines(app, days):
        print(line)


def _first_origin(app: App) -> str:
    groups = load_groups(app.db, app.index, role="origin")
    return groups[0].airports[0] if groups else DEFAULT_ORIGIN
