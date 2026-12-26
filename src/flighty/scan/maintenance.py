"""Periodic housekeeping: fare ageing, digests, priors, cached feeds, training and pruning."""

import logging
import time
from collections.abc import Callable

from flighty.alerts import rules
from flighty.analysis import audit, recall_causes
from flighty.analysis.baseline import refit_distance_priors
from flighty.analysis.group_best import group_bests
from flighty.analysis.season import refit_month_offsets
from flighty.app import App
from flighty.clock import SECONDS_PER_DAY, SECONDS_PER_HOUR, SECONDS_PER_MINUTE, now, today
from flighty.db.backup import back_up
from flighty.geo.groups import enabled_airports
from flighty.learn.calibration import calibrate_latest
from flighty.learn.model import train_and_save
from flighty.providers import HORIZON_SOURCE, ProviderError
from flighty.providers.google import MAX_AIRPORTS_PER_SIDE
from flighty.scan import (
    best_checks,
    bookings,
    flight_log,
    hidden_trips,
    hunts,
    jobs,
    positioning,
    sentinel,
    split,
    way_back,
)
from flighty.scan.arms import EXPLORE_LANE
from flighty.scan.ingest import ingest_quotes, rescore_fares
from flighty.tips.reader import pull_tips

logger = logging.getLogger(__name__)
PROBE_LOG_RETENTION_DAYS = 14
JOB_RETENTION_DAYS = 3
OBSERVATION_RETENTION_DAYS = 400
FARE_AGEING_INTERVAL_S = 600
TIPS_INTERVAL_S = 120
WATCHDOG_INTERVAL_S = 60
HUNT_INTERVAL_S = 120
HIDDEN_TRIP_INTERVAL_S = 900
BOOKINGS_INTERVAL_S = 5 * SECONDS_PER_MINUTE
POSITIONING_INTERVAL_S = 15 * SECONDS_PER_MINUTE
WAY_BACK_INTERVAL_S = 10 * SECONDS_PER_MINUTE
TRAVELPAYOUTS_INTERVAL_S = 6 * SECONDS_PER_HOUR
WATCHED_SOURCES = ("google", EXPLORE_LANE, "skiplagged", HORIZON_SOURCE)


class Maintenance:
    def __init__(self, app: App) -> None:
        self._app = app
        self._last_run: dict[str, float] = {}
        self._started_at = now()
        self._reported_silent: set[str] = set()

    def step(self) -> bool:
        """Runs every task that is due. Always idle afterwards, so the lane sleeps between steps."""
        for name, interval_s, task in self._schedule():
            if time.time() - self._last_run.get(name, 0.0) >= interval_s:
                self._last_run[name] = time.time()
                self._run(name, task)
        return False

    def _schedule(self) -> list[tuple[str, float, Callable[[], object]]]:
        digest_s = self._app.settings.get("alert.digest_interval_min") * SECONDS_PER_MINUTE
        return [
            ("age", FARE_AGEING_INTERVAL_S, self.age_fares),
            ("digest", digest_s, self._app.alerter.flush_digest),
            ("unsent", SECONDS_PER_MINUTE, self._app.alerter.retry_unsent),
            ("priors", SECONDS_PER_HOUR, self.refit_priors),
            ("tips", TIPS_INTERVAL_S, self.pull_tips),
            ("watchdog", WATCHDOG_INTERVAL_S, self.check_silence),
            ("hunts", HUNT_INTERVAL_S, self.advance_hunts),
            ("hidden", HIDDEN_TRIP_INTERVAL_S, self.price_hidden_trips),
            ("bookings", BOOKINGS_INTERVAL_S, self.check_bookings),
            ("positioning", POSITIONING_INTERVAL_S, self.price_gateway_trips),
            ("best now", WAY_BACK_INTERVAL_S, self.price_best_now),
            ("audit", SECONDS_PER_HOUR, self.queue_audit),
            ("recall", SECONDS_PER_HOUR, self.judge_recall),
            ("travelpayouts", TRAVELPAYOUTS_INTERVAL_S, self.pull_travelpayouts),
            ("train", SECONDS_PER_DAY, self.train_model),
            ("prune", SECONDS_PER_DAY, self.prune_logs),
            ("prune history", SECONDS_PER_DAY, self.prune_price_history),
            ("backup", SECONDS_PER_DAY, self.back_up_database),
        ]

    def age_fares(self) -> None:
        app = self._app
        stale_before = now() - app.settings.get("fare.stale_after_h") * SECONDS_PER_HOUR
        expire_before = now() - app.settings.get("fare.expire_after_h") * SECONDS_PER_HOUR
        current_day = today().isoformat()
        with app.db.transaction():
            app.db.execute(
                "UPDATE fare SET state = 'expired' WHERE state != 'expired' "
                "AND (last_seen < ? OR depart_date < ?)",
                (expire_before, current_day),
            )
            app.db.execute(
                "UPDATE fare SET state = 'stale' WHERE state = 'live' AND last_seen < ?",
                (stale_before,),
            )
            app.db.execute(
                "DELETE FROM skiplag WHERE depart_date < ? OR last_seen < ?",
                (current_day, expire_before),
            )
            rules.forget_departed(app.db)
            departed_deals = app.deals.expire_departed()
        for deal_id in departed_deals:
            app.alerter.mark_expired(deal_id)

    def check_silence(self) -> None:
        """Reports each source once when it stops answering, and again after it has answered."""
        if not self._app.settings.get("scan.enabled"):
            self._reported_silent.clear()
            return
        limit_min = self._app.settings.get("alert.silence_after_min")
        for source in WATCHED_SOURCES:
            silent_min = self._silent_min(source)
            if silent_min < limit_min:
                self._reported_silent.discard(source)
            elif source not in self._reported_silent:
                self._reported_silent.add(source)
                self._app.alerter.announce_silence(source, silent_min)

    def price_hidden_trips(self) -> None:
        app = self._app
        hidden_trips.forget_stale(app.db)
        hidden_trips.advance(app.db, tuple(self._origins()), app.settings.get("trip.max_stops"))

    def check_bookings(self) -> None:
        bookings.advance(self._app.db, self._app.settings.get("trip.max_stops"))

    def price_gateway_trips(self) -> None:
        positioning.forget_stale(self._app.db)
        positioning.advance(self._app)

    def price_best_now(self) -> None:
        app = self._app
        way_back.forget_stale(app.db)
        flight_log.forget_departed(app.db)
        bests = group_bests(app.db, app.index)
        one_ways = [best.one_way.trip for best in bests if best.one_way]
        max_stops = app.settings.get("trip.max_stops")
        way_back.advance(app.db, one_ways, tuple(self._origins()), max_stops)
        best_checks.advance(app.db, bests, max_stops)

    def advance_hunts(self) -> None:
        app = self._app
        hunts.forget_stale(app.db)
        split.forget_stale(app.db)
        for rule in rules.load_rules(app.db, app.index):
            hunts.advance(app.db, rule, app.settings)
            split.advance(app.db, app.index, rule, app.settings)

    def queue_audit(self) -> None:
        db = self._app.db
        if jobs.queued_audits(db):
            return
        max_stops = self._app.settings.get("trip.max_stops")
        with db.transaction():
            for fare in audit.fares_to_audit(db):
                jobs.enqueue_audit(db, fare, max_stops)

    def judge_recall(self) -> None:
        recall_causes.record_causes(self._app)

    def pull_tips(self) -> None:
        app = self._app
        for tip in pull_tips(app):
            if tip.worth_an_alert:
                app.alerter.announce_tip(tip)
            if tip.destinations:
                max_stops = app.settings.get("trip.max_stops")
                jobs.enqueue_tip_check(app.db, tip, self._origins(), max_stops)
            app.events.publish("tip", {"title": tip.title})

    def refit_priors(self) -> None:
        app = self._app
        refit_distance_priors(app.db, app.index)
        refit_month_offsets(app.db, app.index)
        app.scorer.reload_priors()
        rescore_fares(app)

    def pull_travelpayouts(self) -> None:
        app = self._app
        if not app.travelpayouts.configured:
            return
        for origin in enabled_airports(app.db, app.index, "origin"):
            self._pull_origin(origin)

    def back_up_database(self) -> None:
        back_up(self._app.db, today())

    def train_model(self) -> None:
        if train_and_save(self._app):
            calibrate_latest(self._app)

    def prune_logs(self) -> None:
        db = self._app.db
        with db.transaction():
            db.execute(
                "DELETE FROM probe_log WHERE at < ?",
                (now() - PROBE_LOG_RETENTION_DAYS * SECONDS_PER_DAY,),
            )
            db.execute(
                "DELETE FROM job WHERE created_at < ?",
                (now() - JOB_RETENTION_DAYS * SECONDS_PER_DAY,),
            )

    def prune_price_history(self) -> None:
        """Drops observations the timing model has outgrown and sentinel prices out of use."""
        db = self._app.db
        oldest_kept = now() - OBSERVATION_RETENTION_DAYS * SECONDS_PER_DAY
        with db.transaction():
            db.execute("DELETE FROM observation WHERE seen_at < ?", (oldest_kept,))
            sentinel.forget_prices_out_of_use(db)

    def _silent_min(self, source: str) -> int:
        last_success = self._app.db.scalar(
            "SELECT MAX(at) FROM probe_log WHERE ok = 1 AND provider = ?", (source,)
        )
        return (now() - (last_success or self._started_at)) // SECONDS_PER_MINUTE

    def _origins(self) -> list[str]:
        origins = enabled_airports(self._app.db, self._app.index, "origin")
        return origins[:MAX_AIRPORTS_PER_SIDE]

    def _pull_origin(self, origin: str) -> None:
        for one_way in (True, False):
            try:
                quotes = self._app.travelpayouts.latest(origin, one_way)
            except ProviderError as error:
                logger.warning("travelpayouts %s failed: %s", origin, error)
                return
            ingest_quotes(self._app, quotes)

    def _run(self, name: str, task: Callable[[], object]) -> None:
        try:
            task()
        except Exception:
            logger.exception("maintenance task %s failed", name)
