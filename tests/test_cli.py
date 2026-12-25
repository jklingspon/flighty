import sys
from dataclasses import replace
from datetime import date

import pytest

from flighty import cli, clock
from flighty.alerts.alerter import ChannelCheck
from flighty.db.rows import VerdictRate
from flighty.learn.model import TrainingReport
from flighty.providers import Findings, ProviderBlockedError, ProviderError, Quote
from stored import store_fare, store_row

TODAY = date(2099, 1, 1)
DEPART, BACK = "2099-03-02", "2099-03-09"
LEAD_DAYS = 5
SCANNED_DAY = "2099-01-06"
CHEAP = Quote("LAX", "NRT", DEPART, "", 410.0, 1, "NH", 700, "", "google")
DEAR = Quote("LAX", "CDG", DEPART, "", 640.0, 0, "AF", 660, "", "google")
FROM_HOME = Quote("SAN", "NRT", DEPART, "", 500.0, 1, "NH", 700, "", "google")


def answer(outcome):
    if isinstance(outcome, Exception):
        raise outcome
    return list(outcome)


class Google:
    def __init__(self, explore=(), search=()) -> None:
        self.outcomes = {"explore": explore, "search": search}
        self.requests = {}

    def explore(self, request) -> list[Quote]:
        self.requests["explore"] = request
        return answer(self.outcomes["explore"])

    def search(self, request) -> list[Quote]:
        self.requests["search"] = request
        return answer(self.outcomes["search"])

    def cheapest(self, request) -> Findings:
        self.requests["cheapest"] = request
        (found,) = answer(self.outcomes["search"])
        dated = replace(found, depart_date=request.depart_date, return_date=request.return_date)
        return Findings([dated], [])


class Skiplagged:
    def __init__(self, anywhere=(), search=()) -> None:
        self.outcomes = {"anywhere": anywhere, "search": search}
        self.asked = []

    def anywhere(self, origin: str, depart_date: str) -> Findings:
        self.asked.append((origin, depart_date))
        return Findings(answer(self.outcomes["anywhere"]), [])

    def search(self, origin: str, destination: str, depart_date: str) -> Findings:
        self.asked.append((origin, destination, depart_date))
        return Findings(answer(self.outcomes["search"]), [])


class Kiwi:
    def __init__(self, quotes=()) -> None:
        self.outcome = quotes
        self.asked = []

    def cheapest_dates(self, request) -> list[Quote]:
        self.asked.append(request)
        return answer(self.outcome)


class Travelpayouts:
    def __init__(self, configured: bool, quotes=()) -> None:
        self.configured = configured
        self.quotes = quotes
        self.asked = []

    def latest(self, origin: str, one_way: bool) -> list[Quote]:
        self.asked.append((origin, one_way))
        return list(self.quotes)


@pytest.fixture
def run(app, monkeypatch, capsys):
    """Runs the command line against the test app and returns the lines it printed."""

    def today() -> date:
        return TODAY

    def run_command(*arguments: str) -> list[str]:
        monkeypatch.setattr(sys, "argv", ["flighty", *arguments])
        cli.main()
        return capsys.readouterr().out.splitlines()

    def app_of(env):
        assert env is app.env
        return app

    def env_of_the_test():
        return app.env

    monkeypatch.setattr(clock, "today", today)
    monkeypatch.setattr(cli, "load_env", env_of_the_test)
    monkeypatch.setattr(cli, "build_app", app_of)
    app.google = Google()
    app.skiplagged = Skiplagged()
    app.kiwi = Kiwi()
    app.travelpayouts = Travelpayouts(configured=False)
    return run_command


def watch(app, name: str, role: str, spec: str) -> int:
    return store_row(app, "watch_group", name=name, role=role, spec=spec)


def test_serve_hands_the_app_to_the_server(app, run, monkeypatch):
    served = []
    monkeypatch.setattr(cli, "run_server", served.append)
    assert run("serve") == []
    assert served == [app]


def test_a_missing_or_unknown_command_exits_with_usage(run, capsys):
    for arguments in ([], ["fly"]):
        with pytest.raises(SystemExit) as stopped:
            run(*arguments)
        assert stopped.value.code == 2
        assert "usage: flighty" in capsys.readouterr().err


def test_doctor_reports_each_provider_with_its_cheapest_quote(app, run):
    app.google = Google(explore=[DEAR, CHEAP], search=[DEAR])
    app.skiplagged = Skiplagged(anywhere=[CHEAP], search=[])
    app.kiwi = Kiwi([DEAR, CHEAP])
    assert run("doctor") == [
        f"ok   google explore: 2 quotes, cheapest {CHEAP}",
        f"ok   google search: 1 quotes, cheapest {DEAR}",
        f"ok   skiplagged anywhere: 1 quotes, cheapest {CHEAP}",
        "ok   skiplagged search: 0 quotes, cheapest None",
        f"ok   kiwi: 2 quotes, cheapest {CHEAP}",
    ]


def test_doctor_reports_a_failing_provider_and_goes_on(app, run):
    app.google = Google(explore=ProviderBlockedError("HTTP 429"), search=[CHEAP])
    app.skiplagged = Skiplagged(anywhere=ProviderError("skiplagged HTTP 502"), search=[CHEAP])
    app.kiwi = Kiwi(ProviderError("kiwi HTTP 502"))
    assert run("doctor") == [
        "FAIL google explore: HTTP 429",
        f"ok   google search: 1 quotes, cheapest {CHEAP}",
        "FAIL skiplagged anywhere: skiplagged HTTP 502",
        f"ok   skiplagged search: 1 quotes, cheapest {CHEAP}",
        "FAIL kiwi: kiwi HTTP 502",
    ]


def test_doctor_asks_from_los_angeles_two_months_out_when_no_origin_is_watched(app, run):
    run("doctor")
    explore, search = app.google.requests["explore"], app.google.requests["search"]
    assert (explore.origin, explore.region, explore.depart_date) == ("LAX", "anywhere", DEPART)
    assert (search.origins, search.destinations) == (("LAX",), ("NRT",))
    assert (search.depart_date, search.return_date) == (DEPART, BACK)
    assert app.skiplagged.asked == [("LAX", DEPART), ("LAX", "SEA", DEPART)]


def test_doctor_asks_from_the_first_watched_origin(app, run):
    watch(app, "Home", "origin", "SAN, LAX")
    watch(app, "Japan", "destination", "Japan")
    run("doctor")
    assert app.google.requests["explore"].origin == "SAN"
    assert app.skiplagged.asked[0] == ("SAN", DEPART)


def test_doctor_checks_travelpayouts_only_when_it_is_configured(app, run):
    assert not any("travelpayouts" in line for line in run("doctor"))
    app.travelpayouts = Travelpayouts(configured=True, quotes=[CHEAP])
    assert run("doctor")[-1] == f"ok   travelpayouts: 1 quotes, cheapest {CHEAP}"
    assert app.travelpayouts.asked == [("LAX", True)]


def scan_one_month(app) -> int:
    """Watches one route and narrows the dates to one day, so the arms are known."""
    app.settings.update({"trip.min_lead_days": LEAD_DAYS, "trip.horizon_days": LEAD_DAYS})
    group_id = watch(app, "Home", "origin", "SAN")
    watch(app, "Tokyo", "destination", "NRT")
    return group_id


def test_scan_once_runs_google_arms_and_prints_the_fares_found(app, run):
    group_id = scan_one_month(app)
    app.google = Google(search=[FROM_HOME])
    counts, outcome, best = run("scan-once", "--probes", "1")
    request = app.google.requests["cheapest"]
    kind = "rt" if request.return_date else "ow"
    dates = " to ".join(filter(None, [SCANNED_DAY, request.return_date]))
    z = app.db.scalar("SELECT z FROM fare")
    assert counts == "11 arms, 2 on the google lane"
    assert outcome == f"group|{group_id}|NRT|2099-01|{kind}: 1 quotes, 0 lows"
    assert best == f"SAN-NRT {dates}: 500, z {z:.2f}"
    assert (request.origins, request.destinations) == (("SAN",), ("NRT",))
    assert request.depart_date == SCANNED_DAY


def test_scan_once_runs_six_probes_unless_told_otherwise(app, run):
    scan_one_month(app)
    app.google = Google(search=[FROM_HOME])
    lines = run("scan-once")
    probes = [line for line in lines if line.startswith("group|")]
    assert len(probes) == 6
    assert app.db.scalar("SELECT COUNT(*) FROM probe_log") == 6


def test_scan_once_reports_a_failed_probe(app, run):
    scan_one_month(app)
    app.google = Google(search=ProviderError("search page changed"))
    _, outcome = run("scan-once", "--probes", "1")
    assert outcome.endswith(": failed")
    assert app.db.scalar("SELECT error FROM probe_log") == "search page changed"


def test_scan_once_prints_the_most_underpriced_fares_first(app, run):
    store_fare(app, destination="NRT", price=700.0, z=-0.5)
    store_fare(app, destination="CDG", price=420.4, z=-2.25, return_date="2099-03-09")
    assert run("scan-once", "--probes", "0") == [
        "0 arms, 0 on the google lane",
        "SAN-CDG 2099-03-01 to 2099-03-09: 420, z -2.25",
        "SAN-NRT 2099-03-01: 700, z -0.50",
    ]


def tested_channels(app, monkeypatch, *checks: ChannelCheck) -> None:
    def send_test_messages() -> list[ChannelCheck]:
        return list(checks)

    monkeypatch.setattr(app.alerter, "send_test_messages", send_test_messages)


def test_alert_test_prints_what_each_channel_did_with_its_message(app, run, monkeypatch):
    tested_channels(app, monkeypatch, ChannelCheck("discord", True), ChannelCheck("ntfy", False))
    assert run("alert-test") == ["ok   discord: delivered", "skip ntfy: not configured"]


def test_alert_test_exits_with_an_error_when_a_configured_channel_fails(
    app, run, monkeypatch, capsys
):
    refused = ChannelCheck("ntfy", True, "ntfy answered 403")
    tested_channels(app, monkeypatch, ChannelCheck("discord", True), refused)
    with pytest.raises(SystemExit) as stopped:
        run("alert-test")
    assert stopped.value.code == 1
    assert capsys.readouterr().out.splitlines() == [
        "ok   discord: delivered",
        "FAIL ntfy: ntfy answered 403",
    ]


def test_report_prints_the_measurements_of_the_days_asked_for(app, run, monkeypatch):
    def lines(reported_app, days: int) -> list[str]:
        assert reported_app is app
        return [f"measured over {days} days"]

    monkeypatch.setattr(cli, "report_lines", lines)
    assert run("report") == ["measured over 30 days"]
    assert run("report", "--days", "7") == ["measured over 7 days"]


def test_train_says_when_there_is_too_little_to_learn_from(run):
    assert run("train") == ["too few observations to train on"]


def test_train_prints_the_error_of_the_model_beside_the_baseline(app, run, monkeypatch):
    def trained(trained_app) -> TrainingReport:
        assert trained_app is app
        return TrainingReport(rows=3200, mae_model=0.04121, mae_baseline=0.0651)

    def backtested(trained_app) -> list[VerdictRate]:
        return [VerdictRate(run_id=1, verdict="wait", signals=40, drops=30)]

    monkeypatch.setattr(cli, "train_and_save", trained)
    monkeypatch.setattr(cli, "calibrate_latest", backtested)
    assert run("train") == [
        "3200 rows, error 0.0412, baseline 0.0651",
        "wait: 30 of 40 backtested fares dropped",
    ]
