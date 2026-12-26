from functools import partial

import pytest

from api_client import api_client
from flighty.analysis import recall_causes
from flighty.analysis.recall import recall_rows
from flighty.analysis.recall_causes import (
    BEFORE_THE_LOG,
    FARE_NOT_SHOWN,
    SEEN_NOT_A_DEAL,
    SLOT_NEVER_RAN,
    SLOT_STALE,
    record_causes,
    trip_type,
)
from flighty.analysis.report import recall_lines
from flighty.clock import SECONDS_PER_DAY, SECONDS_PER_HOUR, now
from flighty.db.rows import RecallCause
from stored import store_row
from test_query_plans import full_scans

T_POSTED = now() - 10 * SECONDS_PER_HOUR
T_LOG_START = T_POSTED - 20 * SECONDS_PER_DAY
TOKYO_TITLE = "Los Angeles to Tokyo, Japan for only $400 roundtrip"
OUTCOMES_OF_ONE_MISS = (
    "published deals to places of interest in the last 7 days: "
    "0 found first, 0 found after the post, 1 missed"
)
SENTINEL = ("google-explore", "sentinel")
EXPLORE_ARM = ("google-explore", "scan")
GROUP_ARM = ("google", "scan")
SKIPLAGGED_ARM = ("skiplagged", "scan")
VERIFICATION = ("google", "verify")


@pytest.fixture
def watching(app):
    """An app that watches Los Angeles and San Diego and has logged probes for three weeks."""
    store_row(app, "watch_group", name="Home", role="origin", spec="LAX, SAN")
    log_sweep(app, SKIPLAGGED_ARM, "SEA>PDX 2099-03-01", T_LOG_START)
    return app


def publish(app, title: str = TOKYO_TITLE, destinations: str = "NRT", **fields) -> int:
    tip = {"matched": "Los Angeles", "price": 400.0, "published_at": T_POSTED} | fields
    link = f"https://blog.invalid/{title}/{destinations}"
    return store_row(
        app,
        "tip",
        source="blog",
        title=title,
        link=link,
        destinations=destinations,
        mistake=0,
        first_seen=now(),
        **tip,
    )


def log_sweep(app, lane: tuple[str, str], label: str, t_run: int, ok: int = 1) -> None:
    provider, purpose = lane
    store_row(
        app,
        "probe_log",
        at=t_run,
        provider=provider,
        kind="explore",
        purpose=purpose,
        label=label,
        ok=ok,
        quotes=0,
        elapsed_ms=100,
    )


def observe(app, price: float, t_seen: int, origin: str = "LAX", return_date: str = "") -> None:
    store_row(
        app,
        "observation",
        seen_at=t_seen,
        source="google",
        origin=origin,
        destination="NRT",
        depart_date="2099-03-01",
        return_date=return_date,
        price=price,
    )


def raise_collapse(app, t_raised: int) -> None:
    store_row(
        app,
        "sentinel_hit",
        at=t_raised,
        origin="LAX",
        destination="NRT",
        cabin="economy",
        depart_date="2099-03-01",
        price=100.0,
        usual=900.0,
        confirmed_round_trip=250.0,
        reason="test",
    )


def stored_cause(app) -> RecallCause:
    record_causes(app)
    return app.db.select_one(RecallCause, f"SELECT {RecallCause.columns()} FROM recall_cause")


def test_a_deal_posted_before_the_probe_log_begins_cannot_be_explained(watching):
    publish(watching, published_at=T_LOG_START - SECONDS_PER_HOUR)
    cause = stored_cause(watching)
    assert (cause.cause, cause.cover, cause.cover_age_s) == (BEFORE_THE_LOG, "", None)


def test_without_a_probe_log_every_deal_was_posted_before_it(app):
    publish(app)
    assert stored_cause(app).cause == BEFORE_THE_LOG


def test_a_sweep_that_ran_shortly_before_the_post_did_not_show_the_fare(watching):
    publish(watching)
    log_sweep(watching, SENTINEL, "LAX>AS 2099-03-01 ow economy", T_POSTED - 3600)
    cause = stored_cause(watching)
    assert cause.cause == FARE_NOT_SHOWN
    assert (cause.cover, cause.cover_age_s) == ("sentinel LAX>AS economy", 3600)
    assert (cause.seen_price, cause.seen_z, cause.trip) == (None, None, "rt")


@pytest.mark.parametrize("area", ["Japan", "Asia"])
def test_a_sweep_of_the_country_or_the_continent_covers_its_cities(watching, area):
    publish(watching)
    log_sweep(watching, ("kiwi", "sentinel"), f"LAX>{area} 2099-03-01 rt economy", T_POSTED - 60)
    assert stored_cause(watching).cover == f"sentinel LAX>{area} economy"


def test_the_newest_covering_sweep_before_the_post_is_the_one_named(watching):
    publish(watching)
    t_arm_ran = T_POSTED - 2 * SECONDS_PER_HOUR
    log_sweep(watching, GROUP_ARM, "SAN+LAX>NRT 2099-03-01/2099-03-08", t_arm_ran)
    log_sweep(watching, EXPLORE_ARM, "LAX>anywhere 2099-04-01 ow economy", T_POSTED - 60)
    log_sweep(watching, EXPLORE_ARM, "LAX>AS 2099-04-01 ow economy", T_POSTED + 60)
    assert stored_cause(watching).cover == "google-explore LAX>anywhere 2099-04 ow"
    watching.db.execute("DELETE FROM probe_log WHERE label LIKE 'LAX>anywhere%'")
    cause = stored_cause(watching)
    assert (cause.cover, cause.cover_age_s) == ("google SAN+LAX>NRT 2099-03 rt", 7200)


def test_sweeps_of_other_places_failed_sweeps_and_job_searches_cover_nothing(watching):
    publish(watching)
    sweep = partial(log_sweep, watching, SENTINEL)
    sweep("LAX>EU 2099-03-01 ow economy", T_POSTED - 60)
    sweep("SEA>AS 2099-03-01 ow economy", T_POSTED - 60)
    sweep("LAX>AS 2099-03-01 ow economy", T_POSTED - 60, ok=0)
    log_sweep(watching, VERIFICATION, "LAX>NRT 2099-03-01", T_POSTED - 60)
    cause = stored_cause(watching)
    assert (cause.cause, cause.cover_age_s) == (SLOT_NEVER_RAN, None)
    assert cause.cover == "sentinel LAX>AS economy"


def test_an_origin_the_sentinel_does_not_sweep_is_covered_by_its_explore_arm(watching):
    watching.settings.update({"sentinel.origins": "SAN"})
    publish(watching)
    assert stored_cause(watching).cover == "google-explore LAX>AS"


def test_a_keyword_wider_than_one_origin_is_covered_from_any_tracked_origin(watching):
    publish(watching, matched="Southern California")
    log_sweep(watching, SENTINEL, "SAN>AS 2099-03-01 ow business", T_POSTED - 60)
    assert stored_cause(watching).cover == "sentinel SAN>AS business"


def test_a_slot_that_last_ran_days_before_the_post_was_stale(watching):
    publish(watching)
    t_ran = T_POSTED - 5 * SECONDS_PER_DAY
    log_sweep(watching, SENTINEL, "LAX>AS 2099-03-01 ow economy", t_ran)
    cause = stored_cause(watching)
    assert (cause.cause, cause.cover_age_s) == (SLOT_STALE, 5 * SECONDS_PER_DAY)


def test_a_fare_seen_at_the_published_price_was_scored_as_not_a_deal(watching):
    publish(watching)
    observe(watching, 950.0, T_POSTED - SECONDS_PER_HOUR, return_date="2099-03-08")
    observe(watching, 430.0, T_POSTED - SECONDS_PER_HOUR, return_date="2099-03-09")
    cause = stored_cause(watching)
    usual = watching.scorer.score("LAX", "NRT", "rt", 430.0)
    assert cause.cause == SEEN_NOT_A_DEAL
    assert (cause.seen_price, cause.seen_z) == (430.0, usual.z)


def test_a_route_priced_well_above_the_published_fare_did_not_show_it(watching):
    publish(watching)
    observe(watching, 950.0, T_POSTED - SECONDS_PER_HOUR, return_date="2099-03-08")
    cause = stored_cause(watching)
    assert (cause.cause, cause.seen_price) == (FARE_NOT_SHOWN, 950.0)


def test_a_deal_without_a_published_price_counts_any_sighting_as_seen(watching):
    publish(watching, price=None)
    observe(watching, 950.0, T_POSTED - SECONDS_PER_HOUR, return_date="2099-03-08")
    assert stored_cause(watching).cause == SEEN_NOT_A_DEAL


def test_only_prices_of_the_published_trip_type_origin_and_period_count_as_seen(watching):
    publish(watching)
    observe(watching, 300.0, T_POSTED - SECONDS_PER_HOUR)
    observe(watching, 300.0, T_POSTED - SECONDS_PER_HOUR, origin="SAN", return_date="2099-03-08")
    observe(watching, 300.0, T_POSTED - 4 * SECONDS_PER_DAY, return_date="2099-03-08")
    assert stored_cause(watching).seen_price is None


def test_a_deal_found_late_counts_only_what_was_seen_before_it_was_found(watching):
    publish(watching)
    raise_collapse(watching, T_POSTED + SECONDS_PER_HOUR)
    observe(watching, 300.0, T_POSTED + 2 * SECONDS_PER_HOUR, return_date="2099-03-08")
    assert stored_cause(watching).seen_price is None


def test_a_deal_found_first_has_no_cause(watching):
    publish(watching)
    raise_collapse(watching, T_POSTED - SECONDS_PER_HOUR)
    assert record_causes(watching) == 0
    (row,) = recall_rows(watching.db)
    assert row.cause is None


def test_a_cause_is_judged_again_only_while_the_outcome_can_still_change(watching):
    settled_id = publish(
        watching, "Los Angeles to Tokyo", published_at=T_POSTED - 3 * SECONDS_PER_DAY
    )
    recent_id = publish(watching)
    assert record_causes(watching) == 2
    observe(watching, 300.0, T_POSTED - 3 * SECONDS_PER_DAY, return_date="2099-03-08")
    assert record_causes(watching) == 1
    causes = dict(watching.db.query("SELECT tip_id, cause FROM recall_cause"))
    assert causes == {settled_id: SLOT_NEVER_RAN, recent_id: SEEN_NOT_A_DEAL}


@pytest.mark.parametrize(
    ("title", "named"),
    [
        ("Los Angeles to Tokyo for only $400 roundtrip", "rt"),
        ("$287 RT to Brazil from LAX", "rt"),
        ("LAX to Tokyo for only $115 one-way", "ow"),
        ("Round-trip or one way to Tokyo", ""),
        ("LAX to Copenhagen under $600", ""),
        ("Start a trip to Tokyo", ""),
    ],
)
def test_the_trip_type_is_read_from_the_title_when_it_names_one(title, named):
    assert trip_type(title) == named


def test_the_recall_page_carries_each_cause_and_counts_them(watching):
    publish(watching)
    publish(watching, "Los Angeles to Paris for $300", "CDG")
    observe(watching, 430.0, T_POSTED - SECONDS_PER_HOUR, return_date="2099-03-09")
    record_causes(watching)
    recall = api_client(watching).get("/api/recall").json()
    causes = {row["title"]: row["cause"]["cause"] for row in recall["rows"]}
    assert causes == {TOKYO_TITLE: SEEN_NOT_A_DEAL, "Los Angeles to Paris for $300": SLOT_NEVER_RAN}
    assert recall["causes"] == {SEEN_NOT_A_DEAL: 1, SLOT_NEVER_RAN: 1}


def test_the_report_counts_the_outcomes_and_the_causes(watching):
    publish(watching)
    record_causes(watching)
    assert recall_lines(watching, days=7) == [OUTCOMES_OF_ONE_MISS, f"     1 {SLOT_NEVER_RAN}"]


def test_the_sightings_of_a_published_route_are_read_through_the_route_index(watching):
    publish(watching)
    observe(watching, 430.0, T_POSTED - SECONDS_PER_HOUR, return_date="2099-03-09")
    assert full_scans(watching, partial(recall_causes.record_causes, watching)) == []
