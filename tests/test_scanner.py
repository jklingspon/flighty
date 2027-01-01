import itertools
import queue
import threading
import time
from dataclasses import replace

import pytest

from flighty.analysis.audit import MIN_CHECKS, AuditedFare, record_check
from flighty.clock import days_from_today
from flighty.providers import (
    AreaRequest,
    ExploreRequest,
    Findings,
    HiddenCityQuote,
    ProviderError,
    Quote,
    SearchRequest,
)
from flighty.scan import jobs, sentinel
from flighty.scan import scanner as scanner_module
from flighty.scan.arms import (
    EXPLORE,
    EXPLORE_LANE,
    GROUP,
    SKIPLAGGED_ANYWHERE,
    SKIPLAGGED_ROUTE,
    Arm,
)
from flighty.scan.ingest import ingest_quotes
from flighty.scan.scanner import LANE_STALLED_AFTER_S, Scanner, lane_health
from flighty.trip import Trip
from stored import queued_searches

DEPART = "2099-03-10"
TOKYO = SearchRequest(("SAN",), ("NRT",), DEPART)
FRANCE_TO_CALIFORNIA = AreaRequest("FR", "SAN,LAX", "2099-03-01", "2099-03-31", nights=(7, 14))
ARM_MONTH = days_from_today(60).strftime("%Y-%m")
ADD_GROUP = "INSERT INTO watch_group(name, role, spec) VALUES (?, ?, ?)"
TIMED_OUT = ProviderError("timed out")
LANE_WAIT_S = 10
REPEATED = 2
HIDDEN_FARE = HiddenCityQuote("SAN", "SEA", "", DEPART, 60.0, 100.0, "AS", "")


class TickingClock:
    """A clock that is one second later at every reading."""

    def __init__(self) -> None:
        self._readings = itertools.count(1)

    def time(self) -> float:
        return float(next(self._readings))

    def monotonic(self) -> float:
        return time.monotonic()


class RepeatedStep:
    """A lane step that is idle or fails, and tells when it has run twice."""

    def __init__(self, fails: bool) -> None:
        self._fails = fails
        self._runs = itertools.count(1)
        self.ran_twice = threading.Event()

    def __call__(self) -> bool:
        if next(self._runs) == REPEATED:
            self.ran_twice.set()
        if self._fails:
            raise RuntimeError("step failed")
        return False


def outcome_of(outcome):
    if isinstance(outcome, Exception):
        raise outcome
    return outcome


class Google:
    def __init__(self):
        self.searches = []
        self.sweeps = []
        self.search_outcome = Findings([], [])
        self.sweep_outcome = []

    def cheapest(self, request: SearchRequest) -> Findings:
        self.searches.append(request)
        return outcome_of(self.search_outcome)

    def explore(self, request: ExploreRequest) -> list[Quote]:
        self.sweeps.append(request)
        return outcome_of(self.sweep_outcome)


class Skiplagged:
    def __init__(self):
        self.calls = []
        self.outcome = Findings([], [])
        self.answered = threading.Event()

    def anywhere(self, origin: str, depart_date: str) -> Findings:
        self.calls.append((origin, depart_date))
        return outcome_of(self.outcome)

    def search(self, origin: str, destination: str, depart_date: str) -> Findings:
        self.calls.append((origin, destination, depart_date))
        self.answered.set()
        return outcome_of(self.outcome)


class Kiwi:
    def __init__(self):
        self.requests = []
        self.outcome = []

    def cheapest_dates(self, request: AreaRequest) -> list[Quote]:
        self.requests.append(request)
        return outcome_of(self.outcome)


class CrashingGoogle:
    def __init__(self, crashes: int):
        self.crashes_left = crashes
        self.searches = []
        self.answered = threading.Event()

    def cheapest(self, request: SearchRequest) -> Findings:
        self.searches.append(request)
        if self.crashes_left:
            self.crashes_left -= 1
            raise RuntimeError("an answer nobody planned for")
        self.answered.set()
        return Findings([], [])


class UnconfiguredTravelpayouts:
    configured = False


@pytest.fixture
def google(app):
    app.google = Google()
    return app.google


@pytest.fixture
def skiplagged(app):
    app.skiplagged = Skiplagged()
    return app.skiplagged


@pytest.fixture
def kiwi(app):
    app.kiwi = Kiwi()
    return app.kiwi


@pytest.fixture
def lanes(app):
    quiet = {"scan.enabled": False, "tips.enabled": False, "scan.min_interval_s": 0.0}
    app.settings.update(quiet)
    app.travelpayouts = UnconfiguredTravelpayouts()
    scanner = Scanner(app)
    yield scanner
    scanner.stop()


def watch_tokyo_from_san_diego(app) -> None:
    app.db.execute(ADD_GROUP, ("Home", "origin", "SAN"))
    app.db.execute(ADD_GROUP, ("Tokyo", "destination", "NRT"))


def quote(price: float, destination: str = "NRT", source: str = "google", **changes) -> Quote:
    fare = Quote("SAN", destination, DEPART, "", price, 1, "NH", 700, "", source)
    return replace(fare, **changes)


def arm(kind: str, lane: str, destinations: tuple[str, ...] = (), region: str = "") -> Arm:
    return Arm(f"{kind}|test", lane, kind, ("SAN",), destinations, region, ARM_MONTH, False, 1.0)


def published(inbox: queue.Queue) -> list[dict]:
    messages = []
    while not inbox.empty():
        messages.append(inbox.get_nowait())
    return messages


def job_states(app) -> dict[str, str]:
    return {row["tag"]: row["state"] for row in app.db.query("SELECT tag, state FROM job")}


def probe_purposes(app) -> list[str]:
    return [row["purpose"] for row in app.db.query("SELECT purpose FROM probe_log ORDER BY id")]


def arm_record(app) -> tuple[int, int]:
    return tuple(app.db.one("SELECT runs, hits FROM scan_arm"))


def lane_threads() -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.name.startswith("flighty-")]


def test_no_lane_reports_health_before_the_scanner_starts(app):
    assert Scanner(app).lane_health() == []


def test_started_lanes_report_recent_progress(lanes):
    lanes.start()
    health = lanes.lane_health()
    assert {lane.lane for lane in health} == {
        "google",
        "google-explore",
        "skiplagged",
        "kiwi",
        "requested",
        "maintenance",
    }
    assert all(lane.ok and lane.quiet_s < LANE_STALLED_AFTER_S for lane in health)


def test_a_lane_whose_steps_fail_makes_no_progress(lanes, monkeypatch):
    failing = RepeatedStep(fails=True)
    idle = RepeatedStep(fails=False)
    monkeypatch.setattr(scanner_module, "IDLE_WAIT_S", 0)
    monkeypatch.setattr(scanner_module, "time", TickingClock())
    monkeypatch.setattr(lanes, "google_step", failing)
    monkeypatch.setattr(lanes, "skiplagged_step", idle)
    lanes.start()
    assert failing.ran_twice.wait(LANE_WAIT_S)
    assert idle.ran_twice.wait(LANE_WAIT_S)
    lanes.stop()
    quiet_s = {lane.lane: lane.quiet_s for lane in lanes.lane_health()}
    assert quiet_s["google"] == max(quiet_s.values())
    assert quiet_s["skiplagged"] < quiet_s["google"]


def test_a_lane_is_stalled_after_a_quarter_of_an_hour_without_progress():
    assert lane_health("google", LANE_STALLED_AFTER_S).ok
    assert not lane_health("google", LANE_STALLED_AFTER_S + 1).ok


def test_the_google_lane_is_idle_once_the_daily_budget_is_spent(app, google):
    app.settings.update({"scan.daily_budget": 0})
    jobs.enqueue_search(app.db, TOKYO, 5.0, "check")
    assert not Scanner(app).google_step()
    assert google.searches == []


def test_the_check_of_a_tip_or_a_collapse_may_exceed_the_daily_budget(app, google):
    app.settings.update({"scan.daily_budget": 0})
    jobs.enqueue_search(app.db, TOKYO, jobs.TIP_PRIORITY, "sentinel:1")
    scanner = Scanner(app)
    assert scanner.google_step()
    assert not scanner.google_step()
    assert len(google.searches) == 1


def test_the_google_lane_takes_its_pace_from_the_settings(app, google):
    app.settings.update({"scan.min_interval_s": 1.5})
    Scanner(app).google_step()
    assert app.throttles["google"].min_interval_s == 1.5


def test_every_fourth_turn_goes_to_the_watched_groups_however_long_the_queue_is(app, google):
    watch_tokyo_from_san_diego(app)
    for _ in range(8):
        jobs.enqueue_search(app.db, TOKYO, 5.0, "check")
    scanner = Scanner(app)
    for _ in range(8):
        scanner.google_step()
    assert probe_purposes(app).count("scan") == 2


def test_urgent_checks_do_not_wait_for_the_turn_of_a_scan(app, google):
    watch_tokyo_from_san_diego(app)
    for _ in range(8):
        jobs.enqueue_search(app.db, TOKYO, jobs.TIP_PRIORITY, "sentinel:1")
    scanner = Scanner(app)
    for _ in range(8):
        scanner.google_step()
    assert "scan" not in probe_purposes(app)


def test_the_check_of_a_collapse_goes_before_a_deal_due_for_verification(app, google):
    ingest_quotes(app, [quote(40.0, "KIX", source="skiplagged")])
    jobs.enqueue_search(app.db, TOKYO, jobs.TIP_PRIORITY, "sentinel:1")
    Scanner(app).google_step()
    assert google.searches == [TOKYO]


def test_a_check_asked_for_in_the_interface_goes_before_a_deal_due_for_verification(app, google):
    ingest_quotes(app, [quote(40.0, "KIX", source="skiplagged")])
    jobs.enqueue_fare_check(app.db, Trip("SAN", "NRT", DEPART), max_stops=2)
    Scanner(app).google_step()
    assert google.searches == [SearchRequest(("SAN",), ("NRT",), DEPART, "", 2)]


def test_a_deal_due_for_verification_goes_before_the_queued_jobs(app, google):
    ingest_quotes(app, [quote(40.0, "KIX", source="skiplagged")])
    jobs.enqueue_search(app.db, TOKYO, 5.0, "check")
    assert Scanner(app).google_step()
    assert google.searches == [SearchRequest(("SAN",), ("KIX",), DEPART, "", 2)]
    assert job_states(app) == {"check": "queued"}


def test_a_queued_job_goes_before_the_arms_and_is_published_when_done(app, google):
    watch_tokyo_from_san_diego(app)
    paris = SearchRequest(("SAN",), ("CDG",), DEPART)
    jobs.enqueue_search(app.db, paris, 5.0, "check:SAN-CDG")
    inbox = app.events.subscribe()
    assert Scanner(app).google_step()
    assert google.searches == [paris]
    assert job_states(app) == {"check:SAN-CDG": "done"}
    assert probe_purposes(app) == ["check"]
    assert published(inbox)[-1] == {"topic": "job", "data": {"tag": "check:SAN-CDG"}}


@pytest.mark.parametrize("outcome", [TIMED_OUT, ValueError("travel date is in the past")])
def test_a_job_whose_search_fails_waits_for_a_later_attempt_and_stores_nothing(
    app, google, outcome
):
    google.search_outcome = outcome
    jobs.enqueue_search(app.db, TOKYO, 5.0, "check")
    assert Scanner(app).google_step()
    assert job_states(app) == {"check": "queued"}
    assert jobs.next_search_job(app.db) is None
    assert app.db.scalar("SELECT ok FROM probe_log") == 0
    assert app.db.scalar("SELECT COUNT(*) FROM fare") == 0


def test_the_fares_and_flights_of_an_economy_job_are_stored(app, google):
    flight = quote(610.0, flight_numbers="NH7", t_depart="11:05")
    google.search_outcome = Findings([quote(600.0)], [], flights=[flight])
    jobs.enqueue_search(app.db, TOKYO, 5.0, "check")
    Scanner(app).google_step()
    assert app.db.scalar("SELECT price FROM fare") == 600.0
    assert app.db.scalar("SELECT flight_numbers FROM flight") == "NH7"


def test_business_fares_of_a_job_stay_out_of_the_economy_fare_table(app, google):
    business = SearchRequest(("SAN",), ("NRT",), DEPART, cabin="business")
    google.search_outcome = Findings([quote(2400.0, cabin="business")], [])
    jobs.enqueue_search(app.db, business, 5.0, "sentinel:1")
    Scanner(app).google_step()
    assert job_states(app) == {"sentinel:1": "done"}
    assert app.db.scalar("SELECT COUNT(*) FROM fare") == 0


def test_a_fare_home_is_kept_as_a_way_back_and_can_be_no_deal(app, google):
    home = SearchRequest(("NRT",), ("SAN",), "2099-03-14")
    google.search_outcome = Findings([quote(380.0, "SAN", origin="NRT")], [])
    jobs.enqueue_search(app.db, home, 5.0, "back:NRT|2099-03-14")
    Scanner(app).google_step()
    assert app.db.scalar("SELECT price FROM way_back WHERE away = 'NRT'") == 380.0
    assert app.db.scalar("SELECT price FROM fare WHERE origin = 'NRT'") == 380.0
    assert app.db.scalar("SELECT COUNT(*) FROM deal") == 0


def test_the_live_price_of_a_collapse_is_written_beside_it(app, google):
    swept = quote(1100.0, source=EXPLORE_LANE, cabin="business")
    hit_id = sentinel.store_hit(app.db, sentinel.Collapse(swept, 2500.0, "half its usual price"))
    business = SearchRequest(("SAN",), ("NRT",), DEPART, cabin="business")
    google.search_outcome = Findings([quote(1150.0, cabin="business")], [])
    jobs.enqueue_search(app.db, business, 5.0, f"sentinel:{hit_id}")
    Scanner(app).google_step()
    assert app.db.scalar("SELECT confirmed_one_way FROM sentinel_hit") == 1150.0


def test_an_audit_job_records_the_stored_price_beside_the_live_one(app, google):
    stored = AuditedFare("travelpayouts", 500.0, Trip("SAN", "NRT", DEPART))
    jobs.enqueue_audit(app.db, stored, max_stops=2)
    google.search_outcome = Findings([quote(700.0), quote(505.0)], [])
    Scanner(app).google_step()
    check = app.db.one("SELECT source, stored_price, live_price, matched FROM source_audit")
    assert tuple(check) == ("travelpayouts", 500.0, 505.0, 1)


def test_an_audit_job_that_finds_no_fare_on_the_route_records_no_check(app, google):
    stored = AuditedFare("travelpayouts", 500.0, Trip("SAN", "NRT", DEPART))
    jobs.enqueue_audit(app.db, stored, max_stops=2)
    google.search_outcome = Findings([quote(505.0, "KIX")], [])
    Scanner(app).google_step()
    assert app.db.scalar("SELECT COUNT(*) FROM source_audit") == 0


def test_with_nothing_else_to_do_the_google_lane_searches_a_watched_group(app, google):
    watch_tokyo_from_san_diego(app)
    assert Scanner(app).google_step()
    (request,) = google.searches
    assert (request.origins, request.destinations) == (("SAN",), ("NRT",))
    assert probe_purposes(app) == ["scan"]
    assert arm_record(app) == (1, 0)


def test_a_paused_scan_runs_queued_jobs_and_no_arms(app, google):
    watch_tokyo_from_san_diego(app)
    app.settings.update({"scan.enabled": False})
    jobs.enqueue_search(app.db, TOKYO, 5.0, "check")
    scanner = Scanner(app)
    assert scanner.google_step()
    assert not scanner.google_step()
    assert len(google.searches) == 1


def test_without_watch_groups_the_google_lane_is_idle(app, google):
    assert not Scanner(app).google_step()
    assert google.searches == []


def test_the_explore_lane_sweeps_two_sentinel_slots_then_runs_one_explore_arm(app, google):
    watch_tokyo_from_san_diego(app)
    scanner = Scanner(app)
    assert [scanner.explore_step() for _ in range(3)] == [True, True, True]
    first, second, third = google.sweeps
    assert (first.origin, first.region, first.cabin) == ("LAX", "NA", "economy")
    assert (second.origin, second.region, second.cabin) == ("LAX", "NA", "business")
    assert third.origin == "SAN"
    assert probe_purposes(app) == ["sentinel", "sentinel", "scan"]


def test_a_collapse_in_a_sweep_is_stored_published_and_checked_with_live_searches(app, google):
    collapsed = quote(60.0, source=EXPLORE_LANE, origin="LAX")
    google.sweep_outcome = [collapsed]
    inbox = app.events.subscribe()
    Scanner(app).explore_step()
    hit = app.db.one("SELECT id, price, reason FROM sentinel_hit")
    assert (hit["price"], hit["reason"]) == (60.0, "below the per-distance floor")
    assert {"topic": "deal", "data": {"collapse": hit["id"]}} in published(inbox)
    assert jobs.progress(app.db, f"sentinel:{hit['id']}").queued == 3


def test_an_economy_sweep_is_stored_as_fares_and_followed_up_with_round_trips(app, google):
    google.sweep_outcome = [quote(600.0, source=EXPLORE_LANE, origin="LAX")]
    Scanner(app).explore_step()
    assert app.db.scalar("SELECT source FROM fare") == EXPLORE_LANE
    assert job_states(app) == {"follow:LAX-NRT": "queued"}


def test_a_business_sweep_feeds_the_sentinel_and_leaves_the_fare_table_alone(app, google):
    scanner = Scanner(app)
    scanner.explore_step()
    google.sweep_outcome = [quote(2400.0, source=EXPLORE_LANE, origin="LAX", cabin="business")]
    scanner.explore_step()
    assert app.db.scalar("SELECT cabin FROM sentinel_price") == "business"
    assert app.db.scalar("SELECT COUNT(*) FROM fare") == 0
    assert job_states(app) == {}


def test_a_failed_sweep_still_moves_the_sentinel_on_to_the_next_slot(app, google):
    google.sweep_outcome = TIMED_OUT
    scanner = Scanner(app)
    assert scanner.explore_step()
    assert scanner.explore_step()
    first, second = google.sweeps
    assert first.cabin != second.cabin


def test_the_sentinel_turn_is_idle_without_sentinel_origins(app, google):
    app.settings.update({"sentinel.origins": ""})
    assert not Scanner(app).explore_step()
    assert google.sweeps == []


@pytest.mark.parametrize("stopper", [{"scan.enabled": False}, {"scan.daily_budget": 0}])
def test_the_explore_lane_is_idle_while_paused_or_out_of_budget(app, google, stopper):
    app.settings.update(stopper)
    assert not Scanner(app).explore_step()
    assert google.sweeps == []


def test_the_skiplagged_lane_sweeps_two_gateways_then_runs_one_arm(app, skiplagged):
    watch_tokyo_from_san_diego(app)
    scanner = Scanner(app)
    assert [scanner.skiplagged_step() for _ in range(3)] == [True, True, True]
    first, second = skiplagged.calls[:2]
    assert {first[:2], second[:2]} == {("LAX", "NRT"), ("SAN", "NRT")}
    assert probe_purposes(app) == ["sentinel", "sentinel", "scan"]


def test_a_collapse_at_a_gateway_is_raised_once_for_its_cheapest_fare(app, skiplagged):
    watch_tokyo_from_san_diego(app)
    prices = (61.0, 60.0, 900.0)
    skiplagged.outcome = Findings([quote(price, source="skiplagged") for price in prices], [])
    Scanner(app).skiplagged_step()
    (hit,) = app.db.query("SELECT id, price FROM sentinel_hit")
    assert hit["price"] == 60.0
    assert jobs.progress(app.db, f"sentinel:{hit['id']}").queued == 3


def test_a_gateway_that_could_not_be_swept_makes_way_for_the_next(app, skiplagged):
    watch_tokyo_from_san_diego(app)
    skiplagged.outcome = TIMED_OUT
    scanner = Scanner(app)
    assert scanner.skiplagged_step()
    assert scanner.skiplagged_step()
    first, second = skiplagged.calls
    assert first[0] != second[0]


def test_the_kiwi_lane_prices_whole_areas_one_after_the_other(app, kiwi):
    watch_tokyo_from_san_diego(app)
    app.db.execute("UPDATE watch_group SET weight = 3.0")
    scanner = Scanner(app)
    assert [scanner.kiwi_step(), scanner.kiwi_step()] == [True, True]
    first, second = kiwi.requests
    assert (first.origin, first.area, first.cabin) == ("LAX", "Asia", "economy")
    assert first != second
    assert probe_purposes(app) == ["sentinel", "sentinel"]


def test_the_cheapest_dates_of_an_area_become_fares_and_deals_to_confirm(app, kiwi):
    kiwi.outcome = [quote(40.0, source="kiwi"), quote(441.0, "KIX", source="kiwi")]
    Scanner(app).kiwi_step()
    assert app.db.scalar("SELECT COUNT(*) FROM fare WHERE source = 'kiwi'") == 2
    (deal,) = app.db.query("SELECT destination, state FROM deal")
    assert tuple(deal) == ("NRT", "candidate")


def test_a_round_trip_that_collapses_is_checked_on_its_own_dates(app, kiwi):
    back = "2099-03-20"
    prices = (190.0, 180.0)
    kiwi.outcome = [quote(price, source="kiwi", return_date=back) for price in prices]
    Scanner(app).kiwi_step()
    (hit,) = app.db.query("SELECT id, price, return_date FROM sentinel_hit")
    assert (hit["price"], hit["return_date"]) == (180.0, back)
    assert [request.return_date for request in queued_searches(app)] == ["", back]


def test_a_business_sweep_through_kiwi_stays_out_of_the_economy_fares(app, kiwi, monkeypatch):
    slot = sentinel.Slot("LAX", "NRT", "business", kind="rt")
    monkeypatch.setattr(scanner_module.area_sweep, "slots", lambda app: [slot])
    kiwi.outcome = [quote(2535.0, source="kiwi", cabin="business")]
    Scanner(app).kiwi_step()
    assert app.db.scalar("SELECT price FROM sentinel_price WHERE cabin = 'business'") == 2535.0
    assert app.db.scalar("SELECT COUNT(*) FROM fare") == 0


def test_every_third_kiwi_turn_sweeps_fares_home(app, kiwi):
    watch_tokyo_from_san_diego(app)
    kiwi.outcome = [quote(300.0, "SAN", source="kiwi", origin="NRT")]
    scanner = Scanner(app)
    for _ in range(3):
        scanner.kiwi_step()
    homeward = kiwi.requests[2]
    assert (homeward.origin, homeward.area, homeward.nights) == ("JP", "SAN", None)
    assert probe_purposes(app)[2] == "homeward"
    assert app.db.scalar("SELECT price FROM fare WHERE origin = 'NRT'") == 300.0


def test_an_area_that_could_not_be_swept_makes_way_for_the_next(app, kiwi):
    kiwi.outcome = TIMED_OUT
    scanner = Scanner(app)
    assert [scanner.kiwi_step(), scanner.kiwi_step()] == [True, True]
    first, second = kiwi.requests
    assert first != second


def test_the_kiwi_lane_is_idle_while_paused_or_without_sentinel_origins(app, kiwi):
    app.settings.update({"sentinel.origins": ""})
    assert not Scanner(app).kiwi_step()
    app.settings.update({"sentinel.origins": "LAX", "scan.enabled": False})
    assert not Scanner(app).kiwi_step()
    assert kiwi.requests == []


def test_a_requested_area_is_priced_and_stored(app, kiwi):
    kiwi.outcome = [quote(410.0, "LAX", origin="CDG", source="kiwi")]
    jobs.enqueue_area_searches(app.db, [FRANCE_TO_CALIFORNIA], "search:1")
    scanner = Scanner(app)
    assert [scanner.requested_step(), scanner.requested_step()] == [True, False]
    assert kiwi.requests == [FRANCE_TO_CALIFORNIA]
    assert app.db.scalar("SELECT price FROM fare WHERE origin = 'CDG'") == 410.0
    assert app.db.scalar("SELECT COUNT(*) FROM deal") == 0
    assert app.db.scalar("SELECT state FROM job WHERE kind = 'area'") == "done"


def test_the_cheapest_trips_of_a_requested_area_are_confirmed_once(app, google, kiwi):
    prices = {"SAN": 420.0, "LAX": 410.0, "SEA": 440.0, "PDX": 430.0}
    kiwi.outcome = [quote(price, to, origin="CDG") for to, price in prices.items()]
    twice = [FRANCE_TO_CALIFORNIA, replace(FRANCE_TO_CALIFORNIA, per_city=False)]
    jobs.enqueue_area_searches(app.db, twice, "search:1")
    scanner = Scanner(app)
    assert [scanner.requested_step(), scanner.requested_step()] == [True, True]
    assert [search.destinations for search in queued_searches(app)] == [
        ("LAX",),
        ("SAN",),
        ("PDX",),
    ]


def test_a_requested_fare_of_a_distrusted_source_is_kept_for_the_search_alone(app, kiwi):
    for check in range(MIN_CHECKS):
        wrong = Trip("SAN", "NRT", f"2099-04-{check + 1:02d}")
        record_check(app.db, AuditedFare("kiwi", 100.0, wrong), live_price=500.0)
    kiwi.outcome = [quote(40.0, "NRT", source="kiwi")]
    jobs.enqueue_area_searches(app.db, [FRANCE_TO_CALIFORNIA], "search:1")
    Scanner(app).requested_step()
    assert app.db.scalar("SELECT price FROM fare WHERE destination = 'NRT'") == 40.0
    assert app.db.scalar("SELECT COUNT(*) FROM observation") == 0
    assert app.db.scalar("SELECT COUNT(*) FROM deal") == 0


def test_a_refused_area_search_is_asked_again_at_once(app, kiwi, monkeypatch):
    monkeypatch.setattr(scanner_module, "AREA_RETRY_WAIT_S", 0)
    kiwi.outcome = ProviderError("kiwi: Something went wrong.")
    jobs.enqueue_area_searches(app.db, [FRANCE_TO_CALIFORNIA], "search:1")
    assert Scanner(app).requested_step()
    assert len(kiwi.requests) == scanner_module.AREA_ATTEMPTS
    assert job_states(app) == {"search:1": "queued"}


def test_requested_areas_wait_while_kiwi_is_blocked(app, kiwi):
    app.throttles["kiwi"].record_block()
    jobs.enqueue_area_searches(app.db, [FRANCE_TO_CALIFORNIA], "search:1")
    assert not Scanner(app).requested_step()
    assert kiwi.requests == []


def test_a_queued_hidden_city_lookup_stores_the_fares_and_hidden_fares_it_finds(app, skiplagged):
    ticketed = HiddenCityQuote("SAN", "SEA", "PDX", DEPART, 60.0, 100.0, "AS", "")
    skiplagged.outcome = Findings([quote(95.0, "SEA", source="skiplagged")], [ticketed])
    jobs.enqueue_skiplagged(app.db, "SAN", "SEA", DEPART)
    assert Scanner(app).skiplagged_step()
    assert skiplagged.calls == [("SAN", "SEA", DEPART)]
    assert probe_purposes(app) == ["detail"]
    assert app.db.scalar("SELECT ticketed_destination FROM skiplag") == "PDX"
    assert app.db.scalar("SELECT price FROM fare") == 95.0
    assert job_states(app) == {f"skiplag:SAN-SEA:{DEPART}": "done"}


def test_a_requested_day_keeps_every_flight_and_leaves_the_hidden_city_board_alone(app, skiplagged):
    ticketed = HiddenCityQuote("SAN", "SEA", "PDX", DEPART, 60.0, 100.0, "AS", "")
    flights = [
        replace(quote(price, "SEA", source="skiplagged"), flight_numbers=f"AS{price:.0f}")
        for price in range(100, 120)
    ]
    skiplagged.outcome = Findings(flights, [ticketed])
    jobs.enqueue_day_listings(app.db, [jobs.Listing("SAN", "SEA", DEPART)], "search:1")
    assert Scanner(app).skiplagged_step()
    assert app.db.scalar("SELECT COUNT(*) FROM flight") == len(flights)
    assert app.db.scalar("SELECT COUNT(*) FROM skiplag") == 0
    assert job_states(app) == {"search:1": "done"}


def test_a_hidden_city_lookup_that_fails_waits_for_a_later_attempt(app, skiplagged):
    skiplagged.outcome = TIMED_OUT
    jobs.enqueue_skiplagged(app.db, "SAN", "SEA", DEPART)
    assert Scanner(app).skiplagged_step()
    assert job_states(app) == {f"skiplag:SAN-SEA:{DEPART}": "queued"}
    assert jobs.next_skiplagged_job(app.db) is None


def test_without_sentinel_origins_the_skiplagged_lane_runs_one_of_its_arms(app, skiplagged):
    watch_tokyo_from_san_diego(app)
    app.settings.update({"sentinel.origins": ""})
    assert Scanner(app).skiplagged_step()
    (call,) = skiplagged.calls
    assert call[0] == "SAN"
    assert arm_record(app) == (1, 0)


def test_without_watch_groups_the_skiplagged_lane_is_idle(app, skiplagged):
    assert not Scanner(app).skiplagged_step()
    assert skiplagged.calls == []


def test_an_arm_whose_request_fails_is_recorded_as_a_miss(app, google):
    google.search_outcome = TIMED_OUT
    assert Scanner(app).run_arm(arm(GROUP, "google", ("NRT",))) is None
    assert arm_record(app) == (1, 0)


def test_an_arm_that_finds_a_deal_is_recorded_as_a_hit(app, google):
    google.search_outcome = Findings([quote(40.0)], [])
    report = Scanner(app).run_arm(arm(GROUP, "google", ("NRT",)))
    assert report.is_hit
    assert arm_record(app) == (1, 1)


def test_an_arm_that_finds_ordinary_fares_stores_them_and_counts_as_a_miss(app, google):
    ingest_quotes(app, [quote(590.0, depart_date="2099-04-01")])
    google.search_outcome = Findings([quote(600.0)], [])
    report = Scanner(app).run_arm(arm(GROUP, "google", ("NRT",)))
    assert report.quotes == 1
    assert arm_record(app) == (1, 0)


def test_a_round_trip_arm_searches_a_date_pair_starting_in_its_month(app, google):
    one_ways = arm(GROUP, "google", ("NRT",))
    Scanner(app).run_arm(replace(one_ways, origins=("SAN", "LAX"), round_trip=True))
    (request,) = google.searches
    assert request.origins == ("SAN", "LAX")
    assert request.depart_date.startswith(ARM_MONTH)
    assert request.return_date > request.depart_date


def test_an_explore_arm_sweeps_its_region_and_follows_up_what_it_finds(app, google):
    google.sweep_outcome = [quote(600.0, source=EXPLORE_LANE)]
    Scanner(app).run_arm(arm(EXPLORE, EXPLORE_LANE, region="AS"))
    (request,) = google.sweeps
    assert (request.origin, request.region) == ("SAN", "AS")
    assert request.depart_date.startswith(ARM_MONTH)
    assert job_states(app) == {"follow:SAN-NRT": "queued"}


def test_a_skiplagged_arm_counts_hidden_fares_as_a_hit_and_asks_for_their_details(app, skiplagged):
    skiplagged.outcome = Findings([], [HIDDEN_FARE])
    Scanner(app).run_arm(arm(SKIPLAGGED_ANYWHERE, "skiplagged"))
    (origin, depart_date) = skiplagged.calls[0]
    assert origin == "SAN"
    assert depart_date.startswith(ARM_MONTH)
    assert arm_record(app) == (1, 1)
    assert job_states(app) == {f"skiplag:SAN-SEA:{DEPART}": "queued"}


def test_a_skiplagged_route_arm_searches_its_one_route(app, skiplagged):
    Scanner(app).run_arm(arm(SKIPLAGGED_ROUTE, "skiplagged", ("SEA",)))
    (origin, destination, depart_date) = skiplagged.calls[0]
    assert (origin, destination) == ("SAN", "SEA")
    assert depart_date.startswith(ARM_MONTH)


def test_new_watch_groups_count_as_arms_once_the_arms_are_invalidated(app):
    scanner = Scanner(app)
    assert scanner.arm_count() == 0
    watch_tokyo_from_san_diego(app)
    assert scanner.arm_count() == 0
    scanner.invalidate_arms()
    assert scanner.arm_count() > 0


def test_started_lanes_work_through_the_queue_and_end_when_stopped(app, lanes):
    app.google = CrashingGoogle(crashes=0)
    jobs.enqueue_search(app.db, TOKYO, 5.0, "check")
    lanes.start()
    assert len(lane_threads()) == 6
    assert app.google.answered.wait(LANE_WAIT_S)
    lanes.stop()
    assert lane_threads() == []
    assert job_states(app) == {"check": "done"}


def test_a_request_that_crashes_makes_way_for_the_next_job(app, lanes, monkeypatch):
    monkeypatch.setattr(scanner_module, "IDLE_WAIT_S", 0)
    app.google = CrashingGoogle(crashes=1)
    jobs.enqueue_search(app.db, TOKYO, 9.0, "crashes")
    jobs.enqueue_search(app.db, TOKYO, 5.0, "check")
    lanes.start()
    assert app.google.answered.wait(LANE_WAIT_S)
    lanes.stop()
    assert job_states(app) == {"crashes": "queued", "check": "done"}


def test_a_blocked_provider_is_left_alone_until_the_block_ends(app, lanes, google, skiplagged):
    app.throttles["google"].record_block()
    jobs.enqueue_search(app.db, TOKYO, 5.0, "check")
    jobs.enqueue_skiplagged(app.db, "SAN", "SEA", DEPART)
    lanes.start()
    assert skiplagged.answered.wait(LANE_WAIT_S)
    lanes.stop()
    assert google.searches == []
    assert job_states(app)["check"] == "queued"
