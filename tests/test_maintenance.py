import time
from dataclasses import replace
from datetime import UTC, datetime
from email.utils import format_datetime
from itertools import permutations

import httpx
import pytest

from factories import stored_fare
from flighty.analysis.deals import DEPARTED
from flighty.analysis.recall_causes import BEFORE_THE_LOG
from flighty.clock import (
    SECONDS_PER_DAY,
    SECONDS_PER_HOUR,
    SECONDS_PER_MINUTE,
    days_from_today,
    now,
)
from flighty.db import insert_into, named
from flighty.db.rows import Fare
from flighty.learn.model import TrainingReport
from flighty.providers import Findings, HiddenCityQuote, ProviderError, Quote
from flighty.scan import jobs, maintenance
from flighty.scan.ingest import ingest_hidden, ingest_quotes
from flighty.scan.maintenance import (
    FARE_AGEING_INTERVAL_S,
    JOB_RETENTION_DAYS,
    PROBE_LOG_RETENTION_DAYS,
    WATCHED_SOURCES,
    Maintenance,
)
from flighty.scan.probe import Prober, search_probe, skiplagged_anywhere_probe
from flighty.tips import sources
from stored import store_row

NTFY = "https://ntfy.invalid/fares"
DEALS = "https://deals.invalid/feed/"
DEPART = "2099-03-10"
YESTERDAY = days_from_today(-1).isoformat()
TOKYO = jobs.SearchRequest(("SAN",), ("NRT",), DEPART)
STORE_FARE = insert_into(Fare.TABLE, Fare.column_names())
ADD_GROUP = "INSERT INTO watch_group(name, role, spec) VALUES (?, ?, ?)"
ADD_RULE = (
    "INSERT INTO watch_rule(name, origins, destinations, depart_from, depart_to, max_price, "
    "enabled) VALUES (?, 'SAN', 'NRT', '2099-03-01', '2099-03-15', 800, ?)"
)
ADD_MATCH = (
    "INSERT INTO rule_match(rule_id, origin, destination, depart_date, return_date, price, "
    "found_at) VALUES (1, 'SAN', 'NRT', ?, '', 400, 0)"
)
LOG_PROBE = (
    "INSERT INTO probe_log(at, provider, kind, purpose, label, ok, quotes, elapsed_ms) "
    "VALUES (?, 'google', 'search', 'scan', 'SAN>NRT', 1, 0, 5)"
)
SILENCE_LIMIT_MIN = 60
SILENT = "flighty gets no answer from"
HISTORY_DAYS = ("2099-03-10", "2099-03-11", "2099-03-12")
AIRPORTS = ("SAN", "LAX", "SEA", "PDX", "NRT", "KIX", "OKD", "CDG")


class ShiftedClock:
    def __init__(self, monkeypatch):
        self._wall_clock = time.time
        self._ahead_s = 0.0
        monkeypatch.setattr(time, "time", self._shifted)

    def advance(self, seconds: float) -> None:
        self._ahead_s += seconds

    def _shifted(self) -> float:
        return self._wall_clock() + self._ahead_s


class Travelpayouts:
    def __init__(self, configured: bool = True, failing_origin: str = ""):
        self.configured = configured
        self.failing_origin = failing_origin
        self.asked = []

    def latest(self, origin: str, one_way: bool) -> list[Quote]:
        self.asked.append((origin, one_way))
        if origin == self.failing_origin:
            raise ProviderError("travelpayouts answered 500")
        return [cached_fare(origin, DEPART if one_way else "2099-04-10")]


class BrokenTravelpayouts:
    @property
    def configured(self) -> bool:
        raise RuntimeError("the client was never built")


class Google:
    def cheapest(self, request) -> Findings:
        return Findings([], [])


class Skiplagged:
    def anywhere(self, origin: str, depart_date: str) -> Findings:
        return Findings([], [])


class Page:
    def __init__(self, text: str):
        self.text = text
        self.status_code = 200
        self.headers = {}

    def raise_for_status(self) -> None:
        return None


@pytest.fixture
def clock(monkeypatch):
    return ShiftedClock(monkeypatch)


@pytest.fixture
def offline(app):
    app.settings.update({"tips.enabled": False})
    app.travelpayouts = Travelpayouts(configured=False)


@pytest.fixture
def pushed_titles(app, monkeypatch):
    titles = []

    def deliver(url: str, **notification) -> httpx.Response:
        titles.append(notification["headers"]["Title"])
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", deliver)
    app.settings.update({"alert.ntfy_url": NTFY})
    return titles


def cached_fare(origin: str, depart_date: str) -> Quote:
    return Quote(origin, "NRT", depart_date, "", 600.0, 1, "NH", 700, "", "travelpayouts")


def live_quote(price: float, destination: str = "NRT", depart_date: str = DEPART) -> Quote:
    return Quote("SAN", destination, depart_date, "", price, 1, "NH", 700, "", "google")


def store_fare_seen(app, destination: str, hours_ago: float, depart_date: str = DEPART) -> None:
    t_seen = now() - int(hours_ago * SECONDS_PER_HOUR)
    fare = stored_fare(destination=destination, depart_date=depart_date, last_seen=t_seen)
    app.db.execute(STORE_FARE, named(fare))


def fare_states(app) -> dict[str, str]:
    rows = app.db.query("SELECT destination, state FROM fare")
    return {row["destination"]: row["state"] for row in rows}


def queued_tags(app) -> list[str]:
    rows = app.db.query("SELECT tag FROM job WHERE state = 'queued' ORDER BY id")
    return [row["tag"] for row in rows]


def log_probe_days_ago(app, days: float) -> None:
    app.db.execute(LOG_PROBE, (now() - int(days * SECONDS_PER_DAY),))


def fares_at_twice_the_prior(app) -> list[Quote]:
    fares = []
    for origin, destination in permutations(AIRPORTS, 2):
        price = 2 * app.scorer.prior_price(origin, destination, "ow")
        to_destination = [live_quote(price, destination, day) for day in HISTORY_DAYS]
        fares += [replace(fare, origin=origin) for fare in to_destination]
    return fares


def finish_next_search(app, ok: bool) -> None:
    jobs.finish_job(app.db, jobs.next_search_job(app.db).id, ok)


def serve_feed(monkeypatch, app, title: str) -> None:
    written = format_datetime(datetime.now(UTC))
    post = f"<title>{title}</title><link>{DEALS}post</link><pubDate>{written}</pubDate>"
    page = Page(f"<rss><channel><item>{post}</item></channel></rss>")

    def get(url: str, **options) -> Page:
        return page

    monkeypatch.setattr(sources.requests, "get", get)
    quiet = {"tips.pages": "", "tips.bluesky": "", "tips.news_feeds": ""}
    app.settings.update(quiet | {"tips.feeds": DEALS})


def test_a_step_runs_the_due_tasks_and_reports_the_lane_idle(app, offline):
    store_fare_seen(app, "NRT", hours_ago=80)
    log_probe_days_ago(app, PROBE_LOG_RETENTION_DAYS + 1)
    assert Maintenance(app).step() is False
    assert fare_states(app) == {"NRT": "stale"}
    assert app.db.scalar("SELECT COUNT(*) FROM probe_log") == 0


def test_a_step_stores_why_a_published_deal_was_missed(app, offline):
    posted = {"published_at": now() - SECONDS_PER_HOUR, "first_seen": now()}
    store_row(
        app,
        "tip",
        source="blog",
        title="Los Angeles to Tokyo",
        link="https://blog.invalid/tokyo",
        matched="Los Angeles",
        destinations="NRT",
        **posted,
    )
    Maintenance(app).step()
    assert app.db.scalar("SELECT cause FROM recall_cause") == BEFORE_THE_LOG


def test_a_task_waits_for_its_interval_before_it_runs_again(app, offline, clock):
    maintenance = Maintenance(app)
    maintenance.step()
    store_fare_seen(app, "NRT", hours_ago=80)
    maintenance.step()
    assert fare_states(app) == {"NRT": "live"}
    clock.advance(FARE_AGEING_INTERVAL_S)
    maintenance.step()
    assert fare_states(app) == {"NRT": "stale"}


def test_the_digest_goes_out_at_the_interval_the_user_set(app, offline, clock):
    app.settings.update({"alert.digest_interval_min": 5})
    maintenance = Maintenance(app)
    maintenance.step()
    ingest_quotes(app, [live_quote(40.0)])
    maintenance.step()
    assert app.db.scalar("SELECT alerted_at FROM deal") is None
    clock.advance(5 * SECONDS_PER_MINUTE)
    maintenance.step()
    assert app.db.scalar("SELECT alerted_price FROM deal") == 40.0


def test_a_failing_task_does_not_stop_the_tasks_after_it(app):
    app.settings.update({"tips.enabled": False})
    app.travelpayouts = BrokenTravelpayouts()
    log_probe_days_ago(app, PROBE_LOG_RETENTION_DAYS + 1)
    Maintenance(app).step()
    assert app.db.scalar("SELECT COUNT(*) FROM probe_log") == 0


def test_fares_go_stale_after_three_days_unseen_and_expire_after_ten(app):
    store_fare_seen(app, "NRT", hours_ago=1)
    store_fare_seen(app, "KIX", hours_ago=73)
    store_fare_seen(app, "CDG", hours_ago=241)
    Maintenance(app).age_fares()
    assert fare_states(app) == {"NRT": "live", "KIX": "stale", "CDG": "expired"}


def test_a_fare_whose_departure_has_passed_expires_however_fresh_it_is(app):
    store_fare_seen(app, "NRT", hours_ago=0, depart_date=YESTERDAY)
    Maintenance(app).age_fares()
    assert fare_states(app) == {"NRT": "expired"}


def test_hidden_city_fares_are_dropped_once_departed_or_long_unseen(app):
    upcoming = HiddenCityQuote("SAN", "SEA", "PDX", DEPART, 60.0, 100.0, "AS", "")
    unseen = HiddenCityQuote("SAN", "PDX", "SEA", DEPART, 60.0, 100.0, "AS", "")
    departed = HiddenCityQuote("LAX", "SEA", "PDX", YESTERDAY, 60.0, 100.0, "AS", "")
    ingest_hidden(app, [upcoming, unseen, departed])
    app.db.execute("UPDATE skiplag SET last_seen = 0 WHERE hidden_destination = 'PDX'")
    Maintenance(app).age_fares()
    kept = app.db.query("SELECT origin, hidden_destination FROM skiplag")
    assert [tuple(row) for row in kept] == [("SAN", "SEA")]


def test_a_deal_and_a_rule_match_end_with_their_departure(app):
    ingest_quotes(app, [live_quote(40.0, depart_date=YESTERDAY)])
    app.db.execute(ADD_MATCH, (YESTERDAY,))
    app.db.execute(ADD_MATCH, (DEPART,))
    Maintenance(app).age_fares()
    expired = app.db.one("SELECT state, expiry_reason FROM deal")
    matches = app.db.query("SELECT depart_date FROM rule_match")
    assert tuple(expired) == ("expired", DEPARTED)
    assert [row["depart_date"] for row in matches] == [DEPART]


def test_every_silent_source_is_reported_once(app, clock, pushed_titles):
    maintenance = Maintenance(app)
    clock.advance((SILENCE_LIMIT_MIN - 1) * SECONDS_PER_MINUTE)
    maintenance.check_silence()
    assert pushed_titles == []
    clock.advance(2 * SECONDS_PER_MINUTE)
    maintenance.check_silence()
    maintenance.check_silence()
    assert pushed_titles == [f"{SILENT} {source}" for source in WATCHED_SOURCES]


def test_silence_is_reported_again_after_the_source_answered_in_between(app, clock, pushed_titles):
    app.google = Google()
    maintenance = Maintenance(app)
    clock.advance(SILENCE_LIMIT_MIN * SECONDS_PER_MINUTE)
    maintenance.check_silence()
    Prober(app).run(search_probe(app, TOKYO, "scan"))
    maintenance.check_silence()
    clock.advance(SILENCE_LIMIT_MIN * SECONDS_PER_MINUTE)
    maintenance.check_silence()
    assert pushed_titles.count(f"{SILENT} google") == 2


def test_an_answering_source_does_not_hide_that_another_is_silent(app, clock, pushed_titles):
    app.google = Google()
    app.skiplagged = Skiplagged()
    maintenance = Maintenance(app)
    clock.advance(SILENCE_LIMIT_MIN * SECONDS_PER_MINUTE)
    Prober(app).run(search_probe(app, TOKYO, "scan"))
    Prober(app).run(skiplagged_anywhere_probe(app, "SAN", DEPART))
    maintenance.check_silence()
    assert pushed_titles == [f"{SILENT} google-explore", f"{SILENT} kiwi"]


def test_a_paused_scan_is_not_reported_as_silent(app, clock, pushed_titles):
    app.settings.update({"scan.enabled": False})
    maintenance = Maintenance(app)
    clock.advance(SILENCE_LIMIT_MIN * SECONDS_PER_MINUTE)
    maintenance.check_silence()
    assert pushed_titles == []


def test_the_best_hidden_city_fares_get_a_way_home_and_a_round_trip_priced(app):
    app.db.execute(ADD_GROUP, ("Home", "origin", "SAN, LAX"))
    ingest_hidden(app, [HiddenCityQuote("SAN", "SEA", "PDX", DEPART, 60.0, 100.0, "AS", "")])
    Maintenance(app).price_hidden_trips()
    fare_id = app.db.scalar("SELECT id FROM skiplag")
    assert queued_tags(app) == [
        f"hidden:{fare_id}|4|back",
        f"hidden:{fare_id}|4|round_trip",
        f"hidden:{fare_id}|7|back",
        f"hidden:{fare_id}|7|round_trip",
    ]
    way_home = jobs.next_search_job(app.db).request
    assert (way_home.origins, way_home.destinations) == (("SEA",), ("SAN", "LAX"))


def test_priced_trips_of_a_hidden_city_fare_that_is_gone_are_forgotten(app):
    app.db.execute("INSERT INTO hidden_trip(skiplag_id, nights, searched_at) VALUES (99, 4, 0)")
    Maintenance(app).price_hidden_trips()
    assert app.db.scalar("SELECT COUNT(*) FROM hidden_trip") == 0


def test_the_best_one_way_of_a_destination_group_gets_fares_home_priced(app):
    app.db.execute(ADD_GROUP, ("Home", "origin", "SAN"))
    app.db.execute(ADD_GROUP, ("Japan", "destination", "Japan"))
    ingest_quotes(app, [live_quote(600.0), live_quote(450.0, "KIX")])
    Maintenance(app).price_best_now()
    assert queued_tags(app) == ["back:KIX|2099-03-14", "back:KIX|2099-03-17"]
    assert jobs.next_search_job(app.db).request.destinations == ("SAN",)


def test_fares_home_and_flights_of_days_gone_by_are_forgotten(app):
    app.db.execute(
        "INSERT INTO way_back(away, back_date, searched_at) VALUES ('NRT', ?, 0)", (YESTERDAY,)
    )
    Maintenance(app).price_best_now()
    assert app.db.scalar("SELECT COUNT(*) FROM way_back") == 0


def test_every_enabled_watch_rule_gets_its_next_round_of_searches(app):
    app.db.execute(ADD_RULE, ("Tokyo", 1))
    app.db.execute(ADD_RULE, ("Tokyo, paused", 0))
    app.settings.update({"trip.horizon_days": 40000})
    Maintenance(app).advance_hunts()
    assert set(queued_tags(app)) == {"hunt:1"}
    assert jobs.progress(app.db, "hunt:1").queued == app.settings.get("hunt.searches_per_round")


def test_fresh_fares_of_cached_sources_are_queued_for_an_audit_once(app):
    cached = [cached_fare("SAN", DEPART), cached_fare("LAX", "2099-03-11")]
    ingest_quotes(app, [*cached, live_quote(610.0, "KIX")])
    maintenance = Maintenance(app)
    maintenance.queue_audit()
    maintenance.queue_audit()
    assert queued_tags(app) == ["audit:travelpayouts", "audit:travelpayouts"]


def test_a_published_mistake_fare_is_pushed_and_priced_from_home(app, monkeypatch, pushed_titles):
    app.db.execute(ADD_GROUP, ("Home", "origin", "SAN, LAX"))
    app.db.execute(ADD_GROUP, ("Japan", "destination", "Japan"))
    serve_feed(monkeypatch, app, "Mistake fare: Boston to Tokyo for $210")
    inbox = app.events.subscribe()
    Maintenance(app).pull_tips()
    tip_id = app.db.scalar("SELECT id FROM tip")
    priced = jobs.next_search_job(app.db)
    assert pushed_titles == ["Mistake fare: Boston to Tokyo for $210"]
    assert jobs.progress(app.db, f"tip:{tip_id}").queued == 8
    assert (priced.request.origins, priced.request.destinations) == (("SAN", "LAX"), ("NRT",))
    assert inbox.get_nowait() == {
        "topic": "tip",
        "data": {"title": "Mistake fare: Boston to Tokyo for $210"},
    }


def test_a_published_deal_from_home_to_an_unwatched_place_is_shown_without_a_price_check(
    app, monkeypatch, pushed_titles
):
    app.db.execute(ADD_GROUP, ("Home", "origin", "SAN"))
    serve_feed(monkeypatch, app, "San Diego to Lima for $250")
    inbox = app.events.subscribe()
    Maintenance(app).pull_tips()
    assert inbox.get_nowait()["data"] == {"title": "San Diego to Lima for $250"}
    assert queued_tags(app) == []
    assert pushed_titles == []


def test_distance_priors_follow_the_prices_seen_once_enough_routes_have_history(app):
    usual_before = app.scorer.prior_price("SAN", "NRT", "ow")
    ingest_quotes(app, fares_at_twice_the_prior(app))
    Maintenance(app).refit_priors()
    assert app.scorer.prior_price("SAN", "NRT", "ow") == pytest.approx(2 * usual_before, rel=0.05)


def test_distance_priors_stay_as_they_are_on_thin_history(app):
    usual_before = app.scorer.prior_price("SAN", "NRT", "ow")
    ingest_quotes(app, [live_quote(900.0)])
    Maintenance(app).refit_priors()
    assert app.scorer.prior_price("SAN", "NRT", "ow") == usual_before


def test_a_stored_fare_is_scored_again_as_the_typical_price_moves(app):
    ingest_quotes(app, [live_quote(900.0)])
    app.db.execute("UPDATE fare SET expected = 100, z = 5")
    Maintenance(app).refit_priors()
    (score,) = app.scorer.score_quotes([live_quote(900.0)])
    assert tuple(app.db.one("SELECT expected, z FROM fare")) == (score.expected, score.z)


def test_travelpayouts_is_left_alone_without_a_token(app):
    app.db.execute(ADD_GROUP, ("Home", "origin", "SAN"))
    app.travelpayouts = Travelpayouts(configured=False)
    Maintenance(app).pull_travelpayouts()
    assert app.travelpayouts.asked == []


def test_cached_one_ways_and_round_trips_are_pulled_for_every_origin_and_stored(app):
    app.db.execute(ADD_GROUP, ("Home", "origin", "SAN, LAX"))
    app.travelpayouts = Travelpayouts()
    Maintenance(app).pull_travelpayouts()
    assert app.travelpayouts.asked == [("SAN", True), ("SAN", False), ("LAX", True), ("LAX", False)]
    assert app.db.scalar("SELECT COUNT(*) FROM fare WHERE source = 'travelpayouts'") == 4


def test_an_origin_travelpayouts_fails_on_is_skipped_and_the_next_one_is_pulled(app):
    app.db.execute(ADD_GROUP, ("Home", "origin", "SAN, LAX"))
    app.travelpayouts = Travelpayouts(failing_origin="SAN")
    Maintenance(app).pull_travelpayouts()
    assert app.travelpayouts.asked == [("SAN", True), ("LAX", True), ("LAX", False)]
    assert app.db.scalar("SELECT COUNT(*) FROM fare WHERE origin = 'LAX'") == 2


def test_the_timing_model_is_not_trained_on_a_handful_of_observations(app):
    ingest_quotes(app, [live_quote(600.0)])
    Maintenance(app).train_model()
    assert app.db.scalar("SELECT COUNT(*) FROM model_run") == 0


def trained_at_once(app) -> TrainingReport:
    return TrainingReport(rows=3200, mae_model=0.04, mae_baseline=0.06)


def test_a_newly_trained_timing_model_is_backtested(app, monkeypatch):
    backtested = []
    monkeypatch.setattr(maintenance, "train_and_save", trained_at_once)
    monkeypatch.setattr(maintenance, "calibrate_latest", backtested.append)
    Maintenance(app).train_model()
    assert backtested == [app]


def test_old_probe_logs_and_finished_jobs_are_pruned_while_waiting_jobs_are_kept(app):
    log_probe_days_ago(app, PROBE_LOG_RETENTION_DAYS + 1)
    log_probe_days_ago(app, PROBE_LOG_RETENTION_DAYS - 1)
    jobs.enqueue_searches(app.db, [TOKYO, TOKYO, TOKYO], 5.0, "sweep")
    finish_next_search(app, ok=True)
    finish_next_search(app, ok=False)
    t_before_retention = now() - (JOB_RETENTION_DAYS + 1) * SECONDS_PER_DAY
    app.db.execute("UPDATE job SET created_at = ?", (t_before_retention,))
    jobs.enqueue_search(app.db, TOKYO, 9.0, "recent")
    finish_next_search(app, ok=True)
    Maintenance(app).prune_logs()
    kept_jobs = app.db.query("SELECT tag, state FROM job ORDER BY id")
    assert app.db.scalar("SELECT COUNT(*) FROM probe_log") == 1
    assert [tuple(row) for row in kept_jobs] == [("recent", "done")]
