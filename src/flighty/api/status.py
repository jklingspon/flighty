"""Counts for the overview and the state of providers, arms, jobs and models."""

from dataclasses import dataclass

from flighty.analysis import audit
from flighty.analysis.deal_outcomes import deal_outcomes
from flighty.api import schemas
from flighty.app import App
from flighty.clock import now, start_of_local_day
from flighty.db.rows import ArmRecord, FittedPrior, LoggedProbe, ModelRun

RECENT_PROBES = 60
TOP_ARMS = 12
JOB_TAGS_SHOWN = 20
MODEL_RUNS_SHOWN = 5
OVERVIEW_COUNTS = (
    "SELECT (SELECT COUNT(*) FROM deal WHERE state = 'live') AS deals_live, "
    "(SELECT COUNT(*) FROM deal WHERE state = 'candidate') AS deals_candidate, "
    "(SELECT COUNT(*) FROM deal WHERE state = 'live' AND tier = 'mistake') AS mistakes_live, "
    "(SELECT COUNT(*) FROM fare WHERE state = 'live') AS fares_live, "
    "(SELECT COUNT(*) FROM route_stat) AS routes, "
    "(SELECT COUNT(*) FROM skiplag) AS skiplags, "
    "(SELECT COUNT(*) FROM probe_log WHERE at >= :day_start) AS probes_today, "
    "(SELECT COUNT(*) FROM probe_log WHERE at >= :day_start AND provider LIKE 'google%') "
    "AS google_today, "
    "(SELECT COUNT(*) FROM job WHERE state = 'queued') AS jobs_queued"
)
PROVIDERS_TODAY = (
    "SELECT provider, COUNT(*) AS probes, SUM(ok) AS ok, AVG(elapsed_ms) AS avg_ms, "
    "SUM(quotes) AS quotes, MAX(CASE WHEN ok = 1 THEN at END) AS last_answer_at "
    "FROM probe_log WHERE at >= ? GROUP BY provider"
)
QUEUED_JOBS_BY_TAG = (
    "SELECT tag, COUNT(*) AS queued FROM job INDEXED BY job_queued_tag WHERE state = 'queued' "
    "GROUP BY tag ORDER BY queued DESC LIMIT ?"
)


@dataclass(frozen=True)
class ProviderDay:
    provider: str
    probes: int
    ok: int
    avg_ms: float
    quotes: int
    last_answer_at: int | None


def overview_counts(app: App) -> schemas.Overview:
    counts = app.db.one(OVERVIEW_COUNTS, {"day_start": start_of_local_day()})
    return schemas.Overview(
        **dict(counts),
        daily_budget=app.settings.get("scan.daily_budget"),
        scan_enabled=app.settings.get("scan.enabled"),
        alerts_configured=_has_alert_channel(app),
        now=now(),
    )


def _has_alert_channel(app: App) -> bool:
    channels = (
        app.settings.get("alert.discord_webhook_url"),
        app.settings.get("alert.ntfy_url"),
        app.env.discord_webhook_url,
    )
    return any(channels)


def system_status(app: App, arm_count: int) -> schemas.SystemData:
    db = app.db
    return schemas.SystemData(
        providers=_providers_today(app),
        recent=db.select(
            LoggedProbe,
            f"SELECT {LoggedProbe.columns()} FROM probe_log ORDER BY id DESC LIMIT ?",
            (RECENT_PROBES,),
        ),
        arms=db.select(
            ArmRecord,
            f"SELECT {ArmRecord.columns()} FROM scan_arm ORDER BY hits DESC, runs DESC LIMIT ?",
            (TOP_ARMS,),
        ),
        arm_count=arm_count,
        arms_run=db.scalar("SELECT COUNT(*) FROM scan_arm"),
        jobs=db.select(schemas.QueuedJobs, QUEUED_JOBS_BY_TAG, (JOB_TAGS_SHOWN,)),
        models=db.select(
            ModelRun,
            f"SELECT {ModelRun.columns()} FROM model_run ORDER BY id DESC LIMIT ?",
            (MODEL_RUNS_SHOWN,),
        ),
        priors=db.select(FittedPrior, f"SELECT {FittedPrior.columns()} FROM distance_prior"),
        travelpayouts_configured=app.travelpayouts.configured,
        audit=audit.match_rates(db, app.settings.get("audit.min_match_rate")),
        deal_outcomes=deal_outcomes(db),
    )


def _providers_today(app: App) -> list[schemas.ProviderStatus]:
    days = app.db.select(ProviderDay, PROVIDERS_TODAY, (start_of_local_day(),))
    return [
        schemas.ProviderStatus(
            provider=day.provider,
            probes=day.probes,
            ok=day.ok,
            avg_ms=day.avg_ms,
            quotes=day.quotes,
            last_answer_at=day.last_answer_at,
            blocked_for_s=_blocked_for_s(app, day.provider),
        )
        for day in days
    ]


def _blocked_for_s(app: App, provider: str) -> int:
    throttle = app.throttles.get(provider)
    return max(0, int(throttle.blocked_until - now())) if throttle else 0
