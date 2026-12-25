"""One request to a provider: paced, timed, logged and counted against the daily budget."""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass

from flighty.app import App
from flighty.clock import now, start_of_local_day
from flighty.db import insert_into
from flighty.providers import (
    HORIZON_SOURCE,
    AreaRequest,
    ExploreRequest,
    Findings,
    ProviderBlockedError,
    ProviderError,
    SearchRequest,
)
from flighty.scan.arms import EXPLORE_LANE

logger = logging.getLogger(__name__)
MAX_ERROR_CHARS = 300
MS_PER_SECOND = 1000
VERIFY = "verify"
LOG_PROBE = insert_into(
    "probe_log",
    ("at", "provider", "kind", "purpose", "label", "ok", "quotes", "elapsed_ms", "error"),
)


@dataclass(frozen=True)
class Probe:
    provider: str
    kind: str
    purpose: str
    label: str
    call: Callable[[], Findings]


def explore_probe(app: App, request: ExploreRequest, purpose: str) -> Probe:
    def explore() -> Findings:
        return Findings(app.google.explore(request), [])

    return Probe(EXPLORE_LANE, "explore", purpose, request.label, explore)


def search_probe(app: App, request: SearchRequest, purpose: str) -> Probe:
    def cheapest() -> Findings:
        return app.google.cheapest(request)

    return Probe("google", "search", purpose, request.label, cheapest)


def area_probe(app: App, request: AreaRequest, purpose: str) -> Probe:
    def cheapest_dates() -> Findings:
        return Findings(app.kiwi.cheapest_dates(request), [])

    return Probe(HORIZON_SOURCE, "area", purpose, request.label, cheapest_dates)


def skiplagged_anywhere_probe(app: App, origin: str, depart_date: str) -> Probe:
    def anywhere() -> Findings:
        return app.skiplagged.anywhere(origin, depart_date)

    return Probe("skiplagged", "anywhere", "scan", f"{origin}>anywhere {depart_date}", anywhere)


def skiplagged_search_probe(
    app: App, route: tuple[str, str], depart_date: str, purpose: str
) -> Probe:
    origin, destination = route

    def search() -> Findings:
        return app.skiplagged.search(origin, destination, depart_date)

    return Probe("skiplagged", "search", purpose, f"{origin}>{destination} {depart_date}", search)


class Prober:
    def __init__(self, app: App) -> None:
        self._app = app

    def run(self, probe: Probe) -> Findings | None:
        """The provider's findings, or None when it failed or refused the request."""
        throttle = self._app.throttles[probe.provider]
        throttle.reserve()
        started = time.monotonic()
        try:
            findings = probe.call()
        except ProviderBlockedError as error:
            backoff_s = throttle.record_block()
            logger.warning("%s blocked, backing off %.0fs: %s", probe.provider, backoff_s, error)
            self._log(probe, started, error=f"blocked: {error}")
            return None
        except ProviderError as error:
            throttle.record_failure()
            self._log(probe, started, error=str(error))
            return None
        except Exception as error:
            logger.exception("%s request crashed: %s", probe.provider, probe.label)
            self._log(probe, started, error=repr(error))
            return None
        throttle.record_success()
        self._log(probe, started, quotes=len(findings.quotes))
        return findings

    def budget_spent(self) -> bool:
        google_probes_today = self._app.db.scalar(
            "SELECT COUNT(*) FROM probe_log WHERE at >= ? AND provider LIKE 'google%'",
            (start_of_local_day(),),
        )
        return google_probes_today >= self._app.settings.get("scan.daily_budget")

    def verify_budget_spent(self) -> bool:
        settings = self._app.settings
        verifications_today = self._app.db.scalar(
            "SELECT COUNT(*) FROM probe_log WHERE at >= ? AND provider = 'google' AND purpose = ?",
            (start_of_local_day(), VERIFY),
        )
        verify_cap = settings.get("scan.daily_budget") * settings.get("scan.verify_budget_share")
        return verifications_today >= verify_cap

    def _log(
        self, probe: Probe, started: float, quotes: int | None = None, error: str = ""
    ) -> None:
        logged = {
            "at": now(),
            "provider": probe.provider,
            "kind": probe.kind,
            "purpose": probe.purpose,
            "label": probe.label,
            "ok": quotes is not None,
            "quotes": quotes or 0,
            "elapsed_ms": int((time.monotonic() - started) * MS_PER_SECOND),
            "error": error[:MAX_ERROR_CHARS],
        }
        self._app.db.execute(LOG_PROBE, logged)
        published = {"provider": probe.provider, "label": probe.label, "error": error}
        self._app.events.publish("probe", published)
