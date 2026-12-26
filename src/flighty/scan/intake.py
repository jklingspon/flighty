"""Takes a probe's findings in: stores them, announces what is new and queues the follow-ups."""

import random

from flighty.alerts import rules
from flighty.analysis import insight
from flighty.analysis.deals import load_deal
from flighty.app import App
from flighty.db.rows import Deal
from flighty.geo.groups import enabled_airports
from flighty.providers import LIVE_SOURCE, Findings, HiddenCityQuote, Quote
from flighty.scan import jobs
from flighty.scan.arms import explore_hubs
from flighty.scan.ingest import IngestReport, ingest_quotes
from flighty.trip import ONE_WAY, ROUND_TRIP

DETAIL_SAVING_RATIO = 0.35
CHEAP_FOLLOW_UPS = 4
RANDOM_FOLLOW_UPS = 4
FOLLOW_UP_QUEUE_LIMIT = 80
MAX_SIBLING_HUBS = 4


def absorb(app: App, findings: Findings) -> IngestReport:
    keep_insight(app, findings)
    report = ingest_quotes(app, findings.quotes)
    for change in report.deal_changes:
        if change.unconfirmed:
            _check_live(app, change.unconfirmed)
        else:
            _after_deal_change(app, change.deal_id, change.is_new)
    _price_matching_one_ways(app, findings.quotes)
    _apply_watch_rules(app, findings.quotes)
    return report


def keep_insight(app: App, findings: Findings) -> None:
    if findings.insight and len(findings.quotes) == 1:
        insight.store_insight(app.db, findings.quotes[0], findings.insight)


def follow_up_round_trips(app: App, quotes: list[Quote]) -> None:
    if jobs.queued_follow_ups(app.db) >= FOLLOW_UP_QUEUE_LIMIT:
        return
    with app.db.transaction():
        for quote in _follow_up_candidates(app, quotes):
            jobs.enqueue_round_trip_follow_up(
                app.db, app.settings, quote.origin, quote.destination, quote.depart_date
            )


def request_hidden_details(app: App, hidden: list[HiddenCityQuote]) -> None:
    for quote in hidden:
        saving = 1 - quote.price / quote.direct_price
        needs_detail = not quote.ticketed_destination and saving >= DETAIL_SAVING_RATIO
        if needs_detail and quote.hidden_destination in app.index:
            jobs.enqueue_skiplagged(
                app.db, quote.origin, quote.hidden_destination, quote.depart_date
            )


def search_around(app: App, deal: Deal) -> None:
    max_stops = app.settings.get("trip.max_stops")
    with app.db.transaction():
        jobs.enqueue_neighbors(app.db, deal, max_stops)
        jobs.enqueue_sale_siblings(app.db, deal, _sibling_routes(app, deal), max_stops)


def _after_deal_change(app: App, deal_id: int, is_new: bool) -> None:
    deal = load_deal(app.db, deal_id)
    if deal.state == "live":
        app.alerter.announce_urgent(deal_id)
        if is_new:
            search_around(app, deal)
    app.events.publish("deal", {"id": deal_id, "state": deal.state})


def _price_matching_one_ways(app: App, quotes: list[Quote]) -> None:
    max_stops = app.settings.get("trip.max_stops")
    for quote in quotes:
        if _could_undercut_one_way(app, quote):
            jobs.enqueue_one_way_match(app.db, quote.trip, max_stops)


def _could_undercut_one_way(app: App, quote: Quote) -> bool:
    if quote.kind != ROUND_TRIP or quote.source != LIVE_SOURCE:
        return False
    typical = app.scorer.expected_price(quote.origin, quote.destination, ONE_WAY)
    return quote.price < typical


def _follow_up_candidates(app: App, quotes: list[Quote]) -> list[Quote]:
    """A cheap one-way hints at a cheap round trip, and the random part covers the rest."""

    def price_against_typical(quote: Quote) -> float:
        typical = app.scorer.expected_price(quote.origin, quote.destination, quote.kind)
        return quote.price / typical

    cheapest_first = sorted(quotes, key=price_against_typical)
    others = cheapest_first[CHEAP_FOLLOW_UPS:]
    sampled = random.sample(others, min(RANDOM_FOLLOW_UPS, len(others)))
    return cheapest_first[:CHEAP_FOLLOW_UPS] + sampled


def _sibling_routes(app: App, deal: Deal) -> list[tuple[str, str]]:
    """The same destination from the other origins, and nearby hubs from the same origin."""
    index = app.index
    origin, destination = deal.origin, deal.destination
    country = index.get(destination).country_code
    origins = enabled_airports(app.db, index, "origin")
    other_origins = [(code, destination) for code in origins if code != origin]
    same_country = [
        hub
        for hub in sorted(explore_hubs(app.db))
        if hub != destination and hub in index and index.get(hub).country_code == country
    ]
    return other_origins + [(origin, hub) for hub in same_country[:MAX_SIBLING_HUBS]]


def _apply_watch_rules(app: App, quotes: list[Quote]) -> None:
    watch_rules = rules.load_rules(app.db, app.index)
    matches = rules.new_matches(app.db, watch_rules, quotes)
    app.alerter.announce_rule_matches(matches)
    for match in matches:
        app.events.publish("deal", {"rule": match.rule.name})
    max_stops = app.settings.get("trip.max_stops")
    for quote in rules.unconfirmed_matches(watch_rules, quotes):
        jobs.enqueue_match_check(app.db, quote.trip, max_stops)


def _check_live(app: App, quote: Quote) -> None:
    jobs.enqueue_fare_check(app.db, quote.trip, app.settings.get("trip.max_stops"))
