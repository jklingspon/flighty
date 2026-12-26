from flighty.analysis import insight
from flighty.analysis.deals import NO_LONGER_OFFERED, PRICE_ROSE, load_deal
from flighty.clock import now
from flighty.db.rows import Deal
from flighty.providers import Findings, PriceInsight, ProviderError, Quote, SearchRequest
from flighty.scan import jobs
from flighty.scan.ingest import ingest_quotes
from flighty.scan.probe import Prober
from flighty.scan.verification import RETRY_AFTER_FAILURE_S, best_quote, verify_next_deal

DEAL_DAY = "2030-03-01"
CACHED = "skiplagged"
NEIGHBOUR_SEARCHES = jobs.sweep_tag("SAN", "NRT")


class Google:
    def __init__(self, outcome: Findings | Exception):
        self.outcome = outcome
        self.requests = []

    def cheapest(self, request: SearchRequest) -> Findings:
        self.requests.append(request)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def quote(price: float, source: str = "google", destination: str = "NRT") -> Quote:
    return Quote("SAN", destination, DEAL_DAY, "", price, 1, "ZZ", 800, "", source)


def priced_at(price: float) -> Google:
    return Google(Findings([quote(price)], []))


def seed_history(app) -> None:
    history = [
        Quote("SAN", "NRT", f"2030-04-{day:02d}", "", 600.0 + day, 1, "ZZ", 800, "", "google")
        for day in range(1, 13)
    ]
    ingest_quotes(app, history)


def open_candidate(app, price: float = 340.0) -> None:
    seed_history(app)
    ingest_quotes(app, [quote(price, source=CACHED)])


def open_live_deal_due_now(app) -> None:
    seed_history(app)
    ingest_quotes(app, [quote(340.0)])
    app.db.execute("UPDATE deal SET next_verify_at = 0")


def the_deal(app) -> Deal:
    return load_deal(app.db, app.db.scalar("SELECT id FROM deal"))


def verify(app) -> bool:
    return verify_next_deal(app, Prober(app))


def test_nothing_is_searched_while_no_deal_is_due(app):
    app.google = priced_at(340.0)
    seed_history(app)
    ingest_quotes(app, [quote(340.0)])
    assert not verify(app)
    assert app.google.requests == []


def test_a_candidate_is_searched_live_on_its_own_route_and_dates(app):
    open_candidate(app)
    app.google = priced_at(345.0)
    assert verify(app)
    assert app.google.requests == [SearchRequest(("SAN",), ("NRT",), DEAL_DAY, "", 2)]
    assert app.db.scalar("SELECT purpose FROM probe_log") == "verify"


def test_a_candidate_confirmed_at_a_low_price_goes_live_and_its_neighbours_are_searched(app):
    open_candidate(app)
    inbox = app.events.subscribe()
    app.google = priced_at(345.0)
    verify(app)
    confirmed = the_deal(app)
    assert (confirmed.state, confirmed.price) == ("live", 345.0)
    assert jobs.progress(app.db, NEIGHBOUR_SEARCHES).queued == 6
    assert {"topic": "deal", "data": {"id": confirmed.id, "state": "live"}} in list(inbox.queue)


def test_a_live_deal_confirmed_again_queues_no_second_round_of_neighbours(app):
    open_live_deal_due_now(app)
    app.google = priced_at(345.0)
    assert verify(app)
    assert the_deal(app).verified_at >= now() - 5
    assert jobs.progress(app.db, NEIGHBOUR_SEARCHES).queued == 0


def test_a_confirmed_mistake_fare_is_announced_at_once(app):
    ingest_quotes(app, [quote(40.0, source=CACHED)])
    app.google = priced_at(42.0)
    verify(app)
    confirmed = the_deal(app)
    assert confirmed.tier == "mistake"
    assert confirmed.alerted_price == 42.0


def test_a_confirmed_ordinary_deal_waits_for_the_digest(app):
    open_candidate(app)
    app.google = priced_at(345.0)
    verify(app)
    assert the_deal(app).alerted_at is None


def test_a_deal_whose_price_rose_expires_with_the_price_found(app):
    open_candidate(app)
    inbox = app.events.subscribe()
    app.google = priced_at(640.0)
    assert verify(app)
    expired = the_deal(app)
    assert (expired.state, expired.expiry_reason, expired.expired_price) == (
        "expired",
        PRICE_ROSE,
        640.0,
    )
    assert {"topic": "deal", "data": {"id": expired.id, "state": "expired"}} in list(inbox.queue)
    assert jobs.progress(app.db, NEIGHBOUR_SEARCHES).queued == 0


def test_a_failed_search_puts_the_verification_off_by_five_minutes(app):
    open_candidate(app)
    app.google = Google(ProviderError("google timed out"))
    assert verify(app)
    postponed = the_deal(app)
    t_retry = now() + RETRY_AFTER_FAILURE_S
    assert postponed.state == "candidate"
    assert t_retry - 5 <= postponed.next_verify_at <= t_retry
    assert not verify(app)
    assert len(app.google.requests) == 1


def test_an_answer_without_the_route_is_a_miss_and_the_second_miss_expires_the_deal(app):
    open_live_deal_due_now(app)
    app.google = Google(Findings([quote(700.0, destination="KIX")], []))
    verify(app)
    assert (the_deal(app).state, the_deal(app).misses) == ("live", 1)
    app.db.execute("UPDATE deal SET next_verify_at = 0")
    verify(app)
    assert (the_deal(app).state, the_deal(app).expiry_reason) == ("expired", NO_LONGER_OFFERED)


def test_the_fares_a_verification_finds_are_stored_like_any_other(app):
    open_live_deal_due_now(app)
    app.google = Google(Findings([quote(345.0), quote(700.0, destination="KIX")], []))
    verify(app)
    assert app.db.scalar("SELECT price FROM fare WHERE destination = 'KIX'") == 700.0


def test_the_typical_range_google_reports_with_the_verified_fare_is_kept(app):
    open_candidate(app)
    typical = PriceInsight(345.0, 500.0, 700.0, ((now(), 345.0),))
    app.google = Google(Findings([quote(345.0)], [], typical))
    verify(app)
    assert insight.typical_range(app.db, "SAN", "NRT", "ow") == (500.0, 700.0)


def test_no_deal_is_verified_once_the_verification_share_of_the_budget_is_used(app):
    open_candidate(app)
    app.settings.update({"scan.daily_budget": 0})
    app.google = priced_at(345.0)
    assert not verify(app)
    assert app.google.requests == []
    assert the_deal(app).state == "candidate"


def test_a_price_that_a_live_search_disproves_leaves_the_history(app):
    open_candidate(app)
    n_before = app.db.scalar("SELECT COUNT(*) FROM observation WHERE source = ?", (CACHED,))
    app.google = priced_at(640.0)
    verify(app)
    assert n_before == 1
    assert app.db.scalar("SELECT COUNT(*) FROM observation WHERE source = ?", (CACHED,)) == 0


def test_the_best_quote_is_the_cheapest_of_the_route_alone():
    findings = Findings(
        [quote(345.0), quote(320.0), quote(90.0, destination="KIX")],
        [],
    )
    assert best_quote(findings, "SAN", "NRT").price == 320.0
    assert best_quote(findings, "SAN", "CDG") is None
