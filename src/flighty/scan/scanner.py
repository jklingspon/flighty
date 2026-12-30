"""Background lanes that spend each provider's request budget."""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from flighty.analysis import audit
from flighty.analysis.audit import AuditedFare
from flighty.app import App
from flighty.clock import now
from flighty.geo.groups import load_groups
from flighty.providers import (
    ECONOMY,
    HORIZON_SOURCE,
    ExploreRequest,
    Findings,
    Quote,
    SearchRequest,
    cheapest_only,
)
from flighty.scan import (
    area_sweep,
    best_checks,
    bookings,
    flight_log,
    hidden_trips,
    homeward,
    hunts,
    intake,
    jobs,
    positioning,
    sentinel,
    split,
    way_back,
)
from flighty.scan.arms import (
    EXPLORE,
    EXPLORE_LANE,
    GROUP,
    SKIPLAGGED_ANYWHERE,
    Arm,
    build_arms,
    explore_hubs,
    pick_arm,
    pick_dates,
    record_outcome,
)
from flighty.scan.ingest import IngestReport, ingest_hidden, store_unconfirmed
from flighty.scan.maintenance import Maintenance
from flighty.scan.probe import (
    Probe,
    Prober,
    area_probe,
    explore_probe,
    search_probe,
    skiplagged_anywhere_probe,
    skiplagged_search_probe,
)
from flighty.scan.verification import best_quote, verify_next_deal

logger = logging.getLogger(__name__)
REQUESTED_LANE = "requested"
IDLE_WAIT_S = 5.0
REQUESTED_IDLE_WAIT_S = 1.0
AREA_ATTEMPTS = 4
AREA_RETRY_WAIT_S = 3.0
MAX_THROTTLE_WAIT_S = 2.0
STOP_WAIT_S = 10.0
ARM_REFRESH_S = 600
SWEEP_TURNS_PER_ARM = 3
GOOGLE_TURNS_PER_ARM = 4
KIWI_TURNS_PER_SWEEP_HOME = 3
LANE_STALLED_AFTER_S = 900.0
SEARCH_RECORDERS = (
    sentinel.record,
    hunts.record,
    split.record,
    hidden_trips.record,
    way_back.record,
    best_checks.record,
    positioning.record,
)
WORKED, IDLE, FAILED = "worked", "idle", "failed"
Step = Callable[[], bool]


@dataclass(frozen=True)
class LaneHealth:
    """How long ago a lane last finished a step or a wait for its provider."""

    lane: str
    quiet_s: float
    ok: bool


class Scanner:
    def __init__(self, app: App) -> None:
        self._app = app
        self._prober = Prober(app)
        self._stop = threading.Event()
        self._lanes: list[threading.Thread] = []
        self._arms: list[Arm] = []
        self._arms_built_at = 0.0
        self._arms_lock = threading.Lock()
        self._maintenance = Maintenance(app)
        self._google_turns = 0
        self._kiwi_turns = 0
        self._explore_turns = 0
        self._skiplagged_turns = 0
        self._t_last_progress: dict[str, float] = {}

    def start(self) -> None:
        steps = {
            "google": self.google_step,
            EXPLORE_LANE: self.explore_step,
            "skiplagged": self.skiplagged_step,
            HORIZON_SOURCE: self.kiwi_step,
            REQUESTED_LANE: self.requested_step,
            "maintenance": self._maintenance.step,
        }
        for name, step in steps.items():
            self._t_last_progress[name] = time.time()
            lane = threading.Thread(
                target=self._run_lane, args=(name, step), name=f"flighty-{name}", daemon=True
            )
            lane.start()
            self._lanes.append(lane)

    def stop(self) -> None:
        """Ends every lane after its current step, waiting a bounded time for a slow request."""
        self._stop.set()
        deadline = time.monotonic() + STOP_WAIT_S
        for lane in self._lanes:
            lane.join(max(0.0, deadline - time.monotonic()))
        self._lanes.clear()

    def invalidate_arms(self) -> None:
        """Makes the next use rebuild the arms, also when a rebuild is running right now."""
        with self._arms_lock:
            self._arms_built_at = 0.0

    def arm_count(self) -> int:
        return len(self._current_arms())

    def lane_health(self) -> list[LaneHealth]:
        """Every started lane with the time since it last made progress."""
        t_now = time.time()
        progress = dict(self._t_last_progress)
        return [lane_health(lane, t_now - t_last) for lane, t_last in progress.items()]

    def google_step(self) -> bool:
        app = self._app
        app.throttles["google"].min_interval_s = app.settings.get("scan.min_interval_s")
        job = jobs.next_search_job(app.db)
        is_urgent = job is not None and job.is_urgent
        if not is_urgent and self._prober.budget_spent():
            return False
        if not is_urgent and verify_next_deal(app, self._prober):
            return True
        if job is None or (not is_urgent and self._is_arm_turn()):
            return self._run_next_arm("google")
        self._run_search_job(job)
        return True

    def _is_arm_turn(self) -> bool:
        """The queue is rarely empty, so the watched groups get a fixed share of the turns."""
        if not self._app.settings.get("scan.enabled"):
            return False
        self._google_turns += 1
        return self._google_turns % GOOGLE_TURNS_PER_ARM == 0

    def explore_step(self) -> bool:
        if self._prober.budget_spent() or not self._app.settings.get("scan.enabled"):
            return False
        self._explore_turns += 1
        if self._explore_turns % SWEEP_TURNS_PER_ARM == 0:
            return self._run_next_arm(EXPLORE_LANE)
        return self._run_sentinel()

    def skiplagged_step(self) -> bool:
        job = jobs.next_skiplagged_job(self._app.db)
        if job:
            self._run_skiplagged_job(job)
            return True
        if not self._app.settings.get("scan.enabled"):
            return False
        self._skiplagged_turns += 1
        is_arm_turn = self._skiplagged_turns % SWEEP_TURNS_PER_ARM == 0
        if not is_arm_turn and self._sweep_next_gateway():
            return True
        return self._run_next_arm("skiplagged")

    def kiwi_step(self) -> bool:
        app = self._app
        if not app.settings.get("scan.enabled"):
            return False
        self._kiwi_turns += 1
        if self._kiwi_turns % KIWI_TURNS_PER_SWEEP_HOME == 0 and self._sweep_homeward():
            return True
        home_slots, gateway_slots = area_sweep.slots(app), area_sweep.gateway_slots(app)
        slot = sentinel.next_slot(app.db, home_slots + gateway_slots)
        if slot is None:
            return False
        findings = self._sweep(slot, area_probe(app, area_sweep.request_for(app, slot), "sentinel"))
        if findings is None:
            return True
        cheapest_dates = sentinel.one_per_route(findings.quotes)
        if slot in gateway_slots:
            positioning.store_sweep(app, cheapest_dates)
            self._raise_collapses(positioning.beating_home(app, cheapest_dates))
            return True
        self._raise_collapses(cheapest_dates)
        if slot.cabin == ECONOMY:
            intake.absorb(app, findings)
        return True

    def _sweep_homeward(self) -> bool:
        app = self._app
        slot = sentinel.next_slot(app.db, homeward.slots(app))
        if slot is None:
            return False
        request = homeward.request_for(app, slot)
        findings = self._sweep(slot, area_probe(app, request, "homeward"))
        if findings is not None:
            store_unconfirmed(app, findings.quotes)
        return True

    def requested_step(self) -> bool:
        """Runs the area searches of the search view at once, beside the paced sweeps."""
        app = self._app
        job = jobs.next_area_job(app.db)
        if job is None or app.throttles[HORIZON_SOURCE].is_blocked:
            return False
        findings = self._ask_until_answered(area_probe(app, job.request, _purpose(job.tag)))
        if findings is not None:
            intake.absorb(app, findings)
            store_unconfirmed(app, findings.quotes)
            flight_log.record(app.db, findings.quotes, now(), most=None)
            jobs.enqueue_confirmations(app.db, findings.quotes, job.request.max_stops, job.tag)
        jobs.finish_job(app.db, job.id, findings is not None)
        app.events.publish("job", {"tag": job.tag})
        return True

    def run_arm(self, arm: Arm) -> IngestReport | None:
        app = self._app
        findings = self._prober.run(self._arm_probe(arm))
        if findings is None:
            record_outcome(app.db, arm.id, hit=False)
            return None
        report = intake.absorb(app, findings)
        if arm.kind == EXPLORE:
            intake.follow_up_round_trips(app, findings.quotes)
        hidden_count = ingest_hidden(app, findings.hidden)
        intake.request_hidden_details(app, findings.hidden)
        record_outcome(app.db, arm.id, report.is_hit or hidden_count > 0)
        return report

    def _ask_until_answered(self, probe: Probe) -> Findings | None:
        """Kiwi refuses some requests that follow one another closely, and answers them later."""
        for _ in range(AREA_ATTEMPTS):
            findings = self._prober.run(probe)
            if findings is not None or self._app.throttles[probe.provider].is_blocked:
                return findings
            self._stop.wait(AREA_RETRY_WAIT_S)
        return None

    def _run_lane(self, name: str, step: Step) -> None:
        idle_wait_s = REQUESTED_IDLE_WAIT_S if name == REQUESTED_LANE else IDLE_WAIT_S
        throttle = self._app.throttles.get(name)
        while not self._stop.is_set():
            wait_s = throttle.seconds_until_ready() if throttle else 0.0
            if wait_s > 0:
                self._stop.wait(min(wait_s, MAX_THROTTLE_WAIT_S))
                self._t_last_progress[name] = time.time()
                continue
            outcome = _outcome(step)
            if outcome is not FAILED:
                self._t_last_progress[name] = time.time()
            if outcome is not WORKED:
                self._stop.wait(idle_wait_s)

    def _current_arms(self) -> list[Arm]:
        app = self._app
        with self._arms_lock:
            if time.time() - self._arms_built_at > ARM_REFRESH_S:
                groups = load_groups(app.db, app.index)
                self._arms = build_arms(groups, app.settings, explore_hubs(app.db))
                self._arms_built_at = time.time()
            return self._arms

    def _run_next_arm(self, lane: str) -> bool:
        if not self._app.settings.get("scan.enabled"):
            return False
        lane_arms = [arm for arm in self._current_arms() if arm.lane == lane]
        arm = pick_arm(self._app.db, lane_arms, self._app.settings.get("scan.arm_max_age_h"))
        if arm is None:
            return False
        self.run_arm(arm)
        return True

    def _arm_probe(self, arm: Arm) -> Probe:
        app = self._app
        depart_date, return_date = pick_dates(arm, app.settings)
        max_stops = app.settings.get("trip.max_stops")
        origin = arm.origins[0]
        if arm.kind == EXPLORE:
            request = ExploreRequest(origin, arm.region, depart_date, max_stops)
            return explore_probe(app, request, "scan")
        if arm.kind == GROUP:
            request = SearchRequest(
                arm.origins, arm.destinations, depart_date, return_date, max_stops
            )
            return search_probe(app, request, "scan")
        if arm.kind == SKIPLAGGED_ANYWHERE:
            return skiplagged_anywhere_probe(app, origin, depart_date)
        return skiplagged_search_probe(app, (origin, arm.destinations[0]), depart_date, "scan")

    def _run_sentinel(self) -> bool:
        app = self._app
        weighted_slots = sentinel.slots(app.settings, sentinel.interest_by_region(app))
        slot = sentinel.next_slot(app.db, weighted_slots)
        if slot is None:
            return False
        request = ExploreRequest(
            slot.origin,
            slot.target,
            sentinel.random_departure(app.settings),
            app.settings.get("trip.max_stops"),
            slot.cabin,
        )
        findings = self._sweep(slot, explore_probe(app, request, "sentinel"))
        if findings is None:
            return True
        self._raise_collapses(findings.quotes)
        if slot.cabin == ECONOMY:
            intake.absorb(app, findings)
            intake.follow_up_round_trips(app, findings.quotes)
        return True

    def _sweep_next_gateway(self) -> bool:
        app = self._app
        slot = sentinel.next_slot(app.db, sentinel.gateway_slots(app))
        if slot is None:
            return False
        route = (slot.origin, slot.target)
        depart_date = sentinel.random_departure(app.settings)
        probe = skiplagged_search_probe(app, route, depart_date, "sentinel")
        findings = self._sweep(slot, probe)
        if findings is None:
            return True
        self._raise_collapses(cheapest_only(findings.quotes))
        intake.absorb(app, findings)
        ingest_hidden(app, findings.hidden)
        return True

    def _sweep(self, slot: sentinel.Slot, probe: Probe) -> Findings | None:
        findings = self._prober.run(probe)
        sentinel.mark_run(self._app.db, slot, swept=findings is not None)
        return findings

    def _raise_collapses(self, quotes: list[Quote]) -> None:
        app = self._app
        collapses = sentinel.judge_sweep(app, quotes)
        for collapse in collapses:
            self._store_collapse(collapse)
        app.alerter.announce_collapses(collapses)

    def _store_collapse(self, collapse: sentinel.Collapse) -> None:
        app = self._app
        hit_id = sentinel.store_hit(app.db, collapse)
        app.events.publish("deal", {"collapse": hit_id})
        jobs.enqueue_collapse_check(
            app.db, hit_id, collapse.quote, app.settings.get("trip.max_stops")
        )

    def _run_search_job(self, job: jobs.SearchJob) -> None:
        app = self._app
        findings = self._prober.run(search_probe(app, job.request, _purpose(job.tag)))
        if findings is not None:
            self._record_search(job, findings)
        jobs.finish_job(app.db, job.id, findings is not None)
        checked = sentinel.close_check(app.db, job.tag)
        if checked:
            app.alerter.announce_checked_collapse(checked)
        app.events.publish("job", {"tag": job.tag})

    def _record_search(self, job: jobs.SearchJob, findings: Findings) -> None:
        app = self._app
        if job.audited:
            self._record_audit(job.audited, findings)
        search = jobs.FinishedSearch(job.tag, job.request, findings.quotes)
        for record in SEARCH_RECORDERS:
            record(app.db, search)
        kept = None if _is_requested(job.tag) else flight_log.FLIGHTS_KEPT_PER_SEARCH
        flight_log.record(app.db, findings.flights, now(), most=kept)
        fallen = bookings.record(app.db, job.tag, findings.flights)
        if fallen:
            app.alerter.announce_cheaper_booking(fallen)
        if job.request.cabin != ECONOMY:
            return
        if _starts_abroad(job.tag):
            store_unconfirmed(app, findings.quotes)
        elif not self._starts_elsewhere(job):
            intake.absorb(app, findings)

    def _starts_elsewhere(self, job: jobs.SearchJob) -> bool:
        """The fares of these searches do not leave from home, so they are no deals."""
        if job.tag.startswith(sentinel.SENTINEL_TAG):
            return job.request.origins[0] in positioning.gateways(self._app)
        return positioning.is_gateway_ticket(job.tag) or bookings.is_booked_trip(job.tag)

    def _record_audit(self, audited: AuditedFare, findings: Findings) -> None:
        found = best_quote(findings, audited.trip.origin, audited.trip.destination)
        if found is not None:
            audit.record_check(self._app.db, audited, found.price)

    def _run_skiplagged_job(self, job: jobs.SkiplaggedJob) -> None:
        app = self._app
        route = (job.origin, job.destination)
        probe = skiplagged_search_probe(app, route, job.depart_date, "detail")
        findings = self._prober.run(probe)
        if findings is not None:
            intake.absorb(app, findings)
            if _is_requested(job.tag):
                flight_log.record(app.db, findings.quotes, now(), most=None)
            else:
                ingest_hidden(app, findings.hidden)
        jobs.finish_job(app.db, job.id, findings is not None)
        app.events.publish("job", {"tag": job.tag})


def lane_health(lane: str, quiet_s: float) -> LaneHealth:
    return LaneHealth(lane, quiet_s, ok=quiet_s <= LANE_STALLED_AFTER_S)


def _outcome(step: Step) -> str:
    """A failing step is logged and its lane goes on, so one error cannot end the lane."""
    try:
        return WORKED if step() else IDLE
    except Exception:
        logger.exception("lane step failed")
        return FAILED


def _starts_abroad(tag: str) -> bool:
    is_split_part = tag.startswith(split.SPLIT_TAG)
    return is_split_part or hidden_trips.is_return_leg(tag) or way_back.is_way_back(tag)


def _is_requested(tag: str) -> bool:
    return tag.startswith(jobs.REQUESTED_TAG_PREFIX)


def _purpose(tag: str) -> str:
    return tag.split(":", 1)[0] or "job"
