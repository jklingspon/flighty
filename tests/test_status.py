import pytest

from api_client import ARMS_BUILT, api_client
from flighty.clock import SECONDS_PER_DAY, now, start_of_local_day
from flighty.providers import SearchRequest
from flighty.providers.travelpayouts import Travelpayouts
from flighty.scan import jobs
from stored import store_fare, store_row

BLOCKED_FOR_S = 90
TO_TOKYO = SearchRequest(("SAN",), ("NRT",), "2099-03-01")


@pytest.fixture
def client(app):
    app.travelpayouts = Travelpayouts("")
    return api_client(app)


def open_deal(app, destination: str, state: str, tier: str = "deal") -> None:
    store_row(
        app,
        "deal",
        origin="SAN",
        destination=destination,
        kind="ow",
        depart_date="2099-03-01",
        price=300.0,
        expected=600.0,
        z=-3.0,
        tier=tier,
        state=state,
        source="google",
        created_at=0,
        next_verify_at=0,
        verify_interval_s=3600,
    )


def log_probe(app, provider: str, t_run: int, **fields) -> None:
    logged = {"ok": 1, "quotes": 0, "elapsed_ms": 100} | fields
    store_row(
        app,
        "probe_log",
        at=t_run,
        provider=provider,
        kind="search",
        purpose="scan",
        label=f"{provider} probe",
        **logged,
    )


def run_arm(app, arm_id: str, runs: int, hits: int) -> None:
    store_row(app, "scan_arm", id=arm_id, runs=runs, hits=hits, last_run=0)


def check_source(app, matched: int) -> None:
    store_row(
        app,
        "source_audit",
        at=now(),
        source="travelpayouts",
        kind="ow",
        origin="SAN",
        destination="NRT",
        depart_date="2099-03-01",
        return_date="",
        stored_price=500.0,
        live_price=500.0 if matched else 900.0,
        matched=matched,
    )


def test_an_empty_database_counts_nothing(app, client):
    overview = client.get("/api/overview").json()
    counted = {
        name: count
        for name, count in overview.items()
        if name not in ("now", "daily_budget", "alerts_configured")
    }
    assert set(counted.values()) == {0, True}
    assert overview["scan_enabled"] is True
    assert overview["daily_budget"] == app.settings.get("scan.daily_budget")
    assert abs(overview["now"] - now()) <= 5


def test_the_overview_counts_deals_fares_and_the_probes_of_today(app, client):
    open_deal(app, "NRT", "live")
    open_deal(app, "KIX", "live", tier="mistake")
    open_deal(app, "CDG", "candidate")
    open_deal(app, "SEA", "expired", tier="mistake")
    store_fare(app, destination="NRT")
    store_fare(app, destination="CDG", state="stale")
    for provider in ("google", "google-explore", "skiplagged"):
        log_probe(app, provider, start_of_local_day())
    log_probe(app, "google", start_of_local_day() - SECONDS_PER_DAY)
    jobs.enqueue_searches(app.db, [TO_TOKYO, TO_TOKYO], 1.0, "sweep:SAN-NRT")
    jobs.finish_job(app.db, jobs.next_search_job(app.db).id, ok=True)
    app.settings.update({"scan.enabled": False, "scan.daily_budget": 50})
    overview = client.get("/api/overview").json()
    assert (overview["deals_live"], overview["deals_candidate"], overview["mistakes_live"]) == (
        2,
        1,
        1,
    )
    assert (overview["fares_live"], overview["jobs_queued"]) == (1, 1)
    assert (overview["probes_today"], overview["google_today"]) == (3, 2)
    assert (overview["scan_enabled"], overview["daily_budget"]) == (False, 50)


@pytest.mark.parametrize("setting", ["alert.discord_webhook_url", "alert.ntfy_url"])
def test_the_overview_says_whether_an_alert_can_reach_anyone(app, client, setting):
    assert client.get("/api/overview").json()["alerts_configured"] is False
    app.settings.update({setting: "https://example.com/hook"})
    assert client.get("/api/overview").json()["alerts_configured"] is True


def test_the_overview_does_not_count_the_observations_no_page_shows(client):
    assert "observations" not in client.get("/api/overview").json()


def test_the_system_page_sums_the_probes_of_each_provider_today(app, client):
    answered_at = now()
    log_probe(app, "google", answered_at, ok=1, quotes=4, elapsed_ms=100)
    log_probe(app, "google-explore", now(), ok=0)
    log_probe(app, "google", now(), ok=0, quotes=0, elapsed_ms=300)
    log_probe(app, "travelpayouts", now(), quotes=9)
    log_probe(app, "skiplagged", start_of_local_day() - SECONDS_PER_DAY)
    app.throttles["google"].blocked_until = now() + BLOCKED_FOR_S
    providers = {
        status["provider"]: status for status in client.get("/api/system").json()["providers"]
    }
    google = providers["google"]
    assert set(providers) == {"google", "google-explore", "travelpayouts"}
    assert google["last_answer_at"] == answered_at
    assert providers["google-explore"]["last_answer_at"] is None
    assert (google["probes"], google["ok"], google["quotes"], google["avg_ms"]) == (2, 1, 4, 200.0)
    assert BLOCKED_FOR_S - 5 <= google["blocked_for_s"] <= BLOCKED_FOR_S
    assert providers["travelpayouts"]["blocked_for_s"] == 0


def test_the_system_page_lists_the_newest_probes_and_the_arms_with_the_most_hits(app, client):
    log_probe(app, "google", now() - 60)
    log_probe(app, "skiplagged", now())
    run_arm(app, "group|1|NRT|2099-03|rt", runs=9, hits=1)
    run_arm(app, "explore|SAN|AS|2099-03|ow", runs=4, hits=3)
    run_arm(app, "skipany|SAN|2099-03", runs=12, hits=1)
    system = client.get("/api/system").json()
    assert [probe["provider"] for probe in system["recent"]] == ["skiplagged", "google"]
    assert [arm["id"] for arm in system["arms"]] == [
        "explore|SAN|AS|2099-03|ow",
        "skipany|SAN|2099-03",
        "group|1|NRT|2099-03|rt",
    ]
    assert (system["arm_count"], system["arms_run"]) == (ARMS_BUILT, 3)


def test_the_system_page_counts_the_queued_jobs_of_each_tag(app, client):
    jobs.enqueue_searches(app.db, [TO_TOKYO], 1.0, "check:SAN-NRT")
    jobs.enqueue_searches(app.db, [TO_TOKYO] * 3, 1.0, "sweep:SAN-NRT")
    jobs.finish_job(app.db, jobs.next_search_job(app.db).id, ok=True)
    assert client.get("/api/system").json()["jobs"] == [{"tag": "sweep:SAN-NRT", "queued": 3}]


def test_the_system_page_shows_the_models_the_priors_and_the_audit(app, client):
    for trained_at in (100, 200):
        store_row(
            app,
            "model_run",
            trained_at=trained_at,
            rows=3200,
            mae_model=0.04,
            mae_baseline=0.06,
            path=f"timing-{trained_at}",
        )
    store_row(
        app, "distance_prior", kind="ow", intercept=1.5, slope=0.6, sigma=0.4, n=900, updated_at=0
    )
    for matched in (1, 1, 0):
        check_source(app, matched)
    system = client.get("/api/system").json()
    (audit,) = system["audit"]
    assert [run["path"] for run in system["models"]] == ["timing-200", "timing-100"]
    assert [(prior["kind"], prior["slope"]) for prior in system["priors"]] == [("ow", 0.6)]
    assert (audit["source"], audit["checks"], audit["matched"]) == ("travelpayouts", 3, 2)
    assert audit["trusted"] is True


def test_the_system_page_says_whether_travelpayouts_has_a_token(app, client):
    assert client.get("/api/system").json()["travelpayouts_configured"] is False
    app.travelpayouts = Travelpayouts("token")
    assert client.get("/api/system").json()["travelpayouts_configured"] is True
