"""Re-prices the deal that is due with a live search and applies the outcome."""

from flighty.app import App
from flighty.clock import now
from flighty.db.rows import Deal
from flighty.providers import Findings, Quote, SearchRequest, cheapest
from flighty.scan import intake
from flighty.scan.ingest import forget_disproved, ingest_quotes
from flighty.scan.probe import VERIFY, Prober, search_probe

RETRY_AFTER_FAILURE_S = 300


def verify_next_deal(app: App, prober: Prober) -> bool:
    """True when a deal was due and the verification budget allowed its search."""
    if prober.verify_budget_spent():
        return False
    due = app.deals.due_for_verification(limit=1)
    if not due:
        return False
    _verify(app, prober, due[0])
    return True


def best_quote(findings: Findings, origin: str, destination: str) -> Quote | None:
    on_route = [
        quote
        for quote in findings.quotes
        if quote.origin == origin and quote.destination == destination
    ]
    return cheapest(on_route)


def _verify(app: App, prober: Prober, deal: Deal) -> None:
    request = SearchRequest(
        (deal.origin,),
        (deal.destination,),
        deal.depart_date,
        deal.return_date,
        app.settings.get("trip.max_stops"),
    )
    findings = prober.run(search_probe(app, request, VERIFY))
    if findings is None:
        _postpone(app, deal.id)
        return
    intake.keep_insight(app, findings)
    ingest_quotes(app, findings.quotes)
    found = best_quote(findings, deal.origin, deal.destination)
    outcome = app.deals.apply_verification(deal.id, found)
    _after_verification(app, deal, outcome)


def _postpone(app: App, deal_id: int) -> None:
    app.db.execute(
        "UPDATE deal SET next_verify_at = ? WHERE id = ?",
        (now() + RETRY_AFTER_FAILURE_S, deal_id),
    )


def _after_verification(app: App, deal: Deal, outcome: str) -> None:
    if outcome == "expired":
        app.alerter.mark_expired(deal.id)
    if outcome == "expired" and deal.state == "candidate":
        forget_disproved(app, deal)
    if outcome == "live":
        app.alerter.announce_urgent(deal.id)
    if outcome == "live" and deal.state == "candidate":
        intake.search_around(app, deal)
    app.events.publish("deal", {"id": deal.id, "state": outcome})
