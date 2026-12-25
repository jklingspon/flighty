from flighty.analysis import audit
from flighty.analysis.audit import AuditedFare
from flighty.providers import Quote
from flighty.scan.ingest import ingest_quotes
from flighty.trip import Trip

AUDITED = AuditedFare("google-explore", 368.0, Trip("LAX", "CDG", "2099-03-01", "2099-03-10"))


def record_checks(app, live_price: float, count: int) -> None:
    for _ in range(count):
        audit.record_check(app.db, AUDITED, live_price)


def explore_quote() -> Quote:
    return Quote(
        "LAX", "CDG", "2099-03-01", "2099-03-10", 368.0, 1, "TP", 900, "", "google-explore"
    )


def test_source_that_quotes_below_live_prices_loses_trust(app):
    record_checks(app, live_price=799.0, count=audit.MIN_CHECKS)
    assert audit.distrusted(app.db, 0.8) == {("google-explore", "rt")}
    assert ingest_quotes(app, [explore_quote()]).quotes == 0


def test_matching_or_cheaper_live_prices_keep_trust(app):
    record_checks(app, live_price=360.0, count=audit.MIN_CHECKS)
    assert audit.distrusted(app.db, 0.8) == set()
    assert ingest_quotes(app, [explore_quote()]).quotes == 1


def test_few_checks_do_not_condemn_a_source(app):
    record_checks(app, live_price=799.0, count=audit.MIN_CHECKS - 1)
    assert audit.distrusted(app.db, 0.8) == set()
