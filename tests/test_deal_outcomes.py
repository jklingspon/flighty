from api_client import api_client
from flighty.analysis.deal_outcomes import DealOutcomes, deal_outcomes
from flighty.analysis.report import deal_lines
from flighty.clock import SECONDS_PER_DAY, now
from flighty.providers.travelpayouts import Travelpayouts
from stored import store_row

MINUTE = 60
DESTINATIONS = ("NRT", "KIX", "OKD", "CDG", "SEA", "PDX", "LAX")


def open_deal(app, source: str, age_min: int, checked_after_min=None, gone_after_min=None) -> None:
    """A deal opened some minutes ago, with the minutes after which it was checked and ended."""
    t_opened = now() - age_min * MINUTE
    is_live_source = source == "google"
    deals_so_far = app.db.scalar("SELECT COUNT(*) FROM deal")
    t_verified = t_opened if is_live_source else None
    if checked_after_min is not None:
        t_verified = t_opened + checked_after_min * MINUTE
    store_row(
        app,
        "deal",
        origin="SAN",
        destination=DESTINATIONS[deals_so_far],
        kind="ow",
        depart_date="2099-03-01",
        price=300.0,
        expected=600.0,
        z=-3.0,
        tier="deal",
        opened_tier="deal",
        opened_source=source,
        state="live" if gone_after_min is None else "expired",
        source=source,
        created_at=t_opened,
        verified_at=t_verified,
        expired_at=None if gone_after_min is None else t_opened + gone_after_min * MINUTE,
        next_verify_at=0,
        verify_interval_s=1800,
    )


def test_deals_are_counted_by_how_their_live_checks_ended(app):
    open_deal(app, "google-explore", age_min=300, checked_after_min=5)
    open_deal(app, "google-explore", age_min=200, checked_after_min=5, gone_after_min=65)
    open_deal(app, "google-explore", age_min=100, gone_after_min=10)
    open_deal(app, "google-explore", age_min=90, gone_after_min=20)
    open_deal(app, "google-explore", age_min=1)
    assert deal_outcomes(app.db) == [
        DealOutcomes(
            tier="deal",
            source="google-explore",
            opened=5,
            confirmed=2,
            expired_unconfirmed=2,
            unchecked=1,
            median_life_s=20 * MINUTE,
        )
    ]


def test_a_deal_opened_by_a_live_search_is_confirmed_only_by_a_later_one(app):
    open_deal(app, "google", age_min=60)
    open_deal(app, "google", age_min=50, gone_after_min=30)
    open_deal(app, "google", age_min=40, checked_after_min=30)
    (live,) = deal_outcomes(app.db)
    assert (live.confirmed, live.expired_unconfirmed, live.unchecked) == (1, 1, 1)
    assert live.false_alarm_share == 0.5


def test_deals_are_split_by_tier_and_source_and_older_ones_are_left_out(app):
    open_deal(app, "google", age_min=10)
    open_deal(app, "skiplagged", age_min=10)
    open_deal(app, "google", age_min=3 * SECONDS_PER_DAY // MINUTE)
    app.db.execute("UPDATE deal SET opened_tier = 'mistake' WHERE source = 'skiplagged'")
    split = [(row.tier, row.source, row.opened) for row in deal_outcomes(app.db, days=2)]
    assert split == [("deal", "google", 1), ("mistake", "skiplagged", 1)]


def test_a_source_whose_deals_are_all_unchecked_has_no_false_alarm_share(app):
    open_deal(app, "google-explore", age_min=1)
    (pending,) = deal_outcomes(app.db)
    assert pending.false_alarm_share is None
    assert pending.median_life_s is None


def test_the_system_page_carries_the_deal_outcomes(app):
    app.travelpayouts = Travelpayouts("")
    open_deal(app, "google-explore", age_min=100, gone_after_min=10)
    (outcomes,) = api_client(app).get("/api/system").json()["deal_outcomes"]
    assert (outcomes["opened"], outcomes["expired_unconfirmed"]) == (1, 1)
    assert outcomes["median_life_s"] == 10 * MINUTE


def test_the_report_prints_one_line_per_tier_and_source(app):
    open_deal(app, "google-explore", age_min=100, gone_after_min=10)
    open_deal(app, "google-explore", age_min=90, checked_after_min=5)
    open_deal(app, "google", age_min=5)
    heading, columns, live, swept = deal_lines(app, days=7)
    assert heading == "deals opened in the last 7 days"
    assert columns.split()[:3] == ["tier", "source", "opened"]
    assert live.split() == ["deal", "google", "1", "0", "0", "1", "-", "-"]
    assert swept.split() == ["deal", "google-explore", "2", "1", "1", "0", "50%", "10", "min"]


def test_the_report_says_when_no_deal_was_opened(app):
    assert deal_lines(app, days=7) == ["no deals opened in the last 7 days"]
