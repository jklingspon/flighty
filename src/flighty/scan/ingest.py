"""Turns provider quotes into observations, fares, route statistics and deals."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from itertools import batched

from flighty.analysis import audit
from flighty.analysis.baseline import Score, refresh_route_stats, route_stats
from flighty.analysis.deals import DealChange
from flighty.app import App
from flighty.bags import price_with_bag
from flighty.clock import SECONDS_PER_HOUR, now
from flighty.db import insert_into, named, upsert_into
from flighty.db.rows import Deal, Fare, RouteStat
from flighty.geo.groups import enabled_airports
from flighty.providers import LIVE_SOURCE, HiddenCityQuote, Quote

NEW_LOW_RATIO = 0.97
MIN_PLAUSIBLE_PRICE = 5.0
OUTLIER_PRIOR_MULTIPLE = 4.0
STORE_OBSERVATION = insert_into(
    "observation",
    (
        "seen_at",
        "source",
        "origin",
        "destination",
        "depart_date",
        "return_date",
        "price",
        "stops",
        "carrier",
        "duration_min",
        "via",
        "cabin",
    ),
)
LIVE_PRICE_HOLDS_S = 6 * SECONDS_PER_HOUR
UPSERT_FARE = upsert_into(
    Fare.TABLE,
    Fare.column_names(),
    key=("origin", "destination", "depart_date", "return_date"),
    kept=("first_seen",),
)
STORE_FARE = (
    f"{UPSERT_FARE} WHERE fare.source != '{LIVE_SOURCE}' OR excluded.source = '{LIVE_SOURCE}' "
    f"OR fare.state != 'live' OR excluded.last_seen - fare.last_seen > {LIVE_PRICE_HOLDS_S}"
)
SKIPLAG_KEY = ("origin", "hidden_destination", "ticketed_destination", "depart_date")
STORE_SKIPLAG = upsert_into(
    "skiplag",
    (*SKIPLAG_KEY, "price", "direct_price", "carrier", "via", "first_seen", "last_seen"),
    key=SKIPLAG_KEY,
    kept=("carrier", "via", "first_seen"),
)
FORGET_DISPROVED = (
    "DELETE FROM observation WHERE origin = ? AND destination = ? AND depart_date = ? "
    "AND return_date = ? AND source != ? AND price <= ?"
)
FARES_PER_BATCH = 500
RESCORE_FARE = (
    "UPDATE fare SET expected = :expected, z = :z WHERE origin = :origin "
    "AND destination = :destination AND depart_date = :depart_date AND return_date = :return_date"
)
Route = tuple[str, str, str]


@dataclass
class IngestReport:
    quotes: int = 0
    new_lows: int = 0
    deal_changes: list[DealChange] = field(default_factory=list)

    @property
    def is_hit(self) -> bool:
        return self.new_lows > 0 or bool(self.deal_changes)


def rescore_fares(app: App) -> None:
    """Sets every current fare against today's typical prices, which move after it is stored."""
    fares = app.db.select(Fare, f"SELECT {Fare.columns()} FROM fare WHERE state != 'expired'")
    for batch in batched(fares, FARES_PER_BATCH):
        scores = app.scorer.score_quotes(batch)
        rescored = [
            named(fare) | {"expected": score.expected, "z": score.z}
            for fare, score in zip(batch, scores, strict=True)
        ]
        app.db.executemany(RESCORE_FARE, rescored)


def ingest_quotes(app: App, quotes: list[Quote]) -> IngestReport:
    """Stores the cheapest usable quote per trip. The batch is read and written as a set."""
    distrusted = audit.distrusted(app.db, app.settings.get("audit.min_match_rate"))
    trusted = [quote for quote in quotes if (quote.source, quote.kind) not in distrusted]
    cheapest = _cheapest_per_key(quote for quote in trusted if _is_usable(app, quote))
    if not cheapest:
        return IngestReport()
    routes = {quote.route for quote in cheapest}
    with app.db.transaction():
        scores = app.scorer.score_quotes(cheapest)
        new_lows = _new_lows(cheapest, route_stats(app.db, routes))
        _store(app, cheapest, scores, now())
        deal_changes = _deal_changes(app, cheapest, scores)
        refresh_route_stats(app.db, routes, app.scorer.seasons)
    return IngestReport(len(cheapest), new_lows, deal_changes)


def store_unconfirmed(app: App, quotes: list[Quote]) -> None:
    """Keeps fares for the search view alone, with no say in deals and usual prices."""
    usable = _cheapest_per_key(quote for quote in quotes if _is_usable(app, quote))
    _store_fares(app, usable, app.scorer.score_quotes(usable), now())


def forget_disproved(app: App, deal: Deal) -> None:
    """Drops the cached prices of a trip that a live search did not find."""
    trip = (deal.origin, deal.destination, deal.depart_date, deal.return_date)
    with app.db.transaction():
        app.db.execute(FORGET_DISPROVED, (*trip, LIVE_SOURCE, deal.price))
        route = (deal.origin, deal.destination, deal.kind)
        refresh_route_stats(app.db, [route], app.scorer.seasons)


def ingest_hidden(app: App, hidden: list[HiddenCityQuote]) -> int:
    min_saving = app.settings.get("skiplag.min_saving_ratio")
    kept = [quote for quote in hidden if _is_worthwhile(app, quote, min_saving)]
    seen_at = now()
    seen = {"first_seen": seen_at, "last_seen": seen_at}
    app.db.executemany(STORE_SKIPLAG, [named(quote) | seen for quote in kept])
    return len(kept)


def _is_usable(app: App, quote: Quote) -> bool:
    known = quote.origin in app.index and quote.destination in app.index
    if not known or quote.origin == quote.destination or quote.price < MIN_PLAUSIBLE_PRICE:
        return False
    ceiling = OUTLIER_PRIOR_MULTIPLE * app.scorer.prior_price(*quote.route)
    return quote.price <= ceiling


def _is_worthwhile(app: App, quote: HiddenCityQuote, min_saving: float) -> bool:
    known = quote.origin in app.index and quote.hidden_destination in app.index
    return known and quote.price <= quote.direct_price * (1 - min_saving)


def _cheapest_per_key(quotes: Iterable[Quote]) -> list[Quote]:
    cheapest: dict[tuple, Quote] = {}
    for quote in quotes:
        current = cheapest.get(quote.key)
        if current is None or price_with_bag(quote) < price_with_bag(current):
            cheapest[quote.key] = quote
    return list(cheapest.values())


def _new_lows(quotes: list[Quote], stats: dict[Route, RouteStat]) -> int:
    """How many quotes clearly undercut the lowest price their route has had."""
    known = [(quote, stats[quote.route]) for quote in quotes if quote.route in stats]
    return sum(quote.price < stat.min_price * NEW_LOW_RATIO for quote, stat in known)


def _store(app: App, quotes: list[Quote], scores: list[Score], seen_at: int) -> None:
    app.db.executemany(STORE_OBSERVATION, [named(quote) | {"seen_at": seen_at} for quote in quotes])
    _store_fares(app, quotes, scores, seen_at)


def _store_fares(app: App, quotes: list[Quote], scores: list[Score], seen_at: int) -> None:
    fares = [_live_fare(quote, score, seen_at) for quote, score in zip(quotes, scores, strict=True)]
    app.db.executemany(STORE_FARE, [named(fare) for fare in fares])


def _live_fare(quote: Quote, score: Score, seen_at: int) -> Fare:
    return Fare(
        origin=quote.origin,
        destination=quote.destination,
        depart_date=quote.depart_date,
        return_date=quote.return_date,
        price=quote.price,
        stops=quote.stops,
        carrier=quote.carrier,
        duration_min=quote.duration_min,
        via=quote.via,
        cabin=quote.cabin,
        t_depart=quote.t_depart,
        flight_numbers=quote.flight_numbers,
        link=quote.link,
        source=quote.source,
        first_seen=seen_at,
        last_seen=seen_at,
        expected=score.expected,
        z=score.z,
        state="live",
    )


def _deal_changes(app: App, quotes: list[Quote], scores: list[Score]) -> list[DealChange]:
    """Only a fare from home can be a deal. A chain search also prices flights between stops."""
    home = enabled_airports(app.db, app.index, "origin")
    considered = [
        app.deals.consider(quote, score)
        for quote, score in zip(quotes, scores, strict=True)
        if not home or quote.origin in home
    ]
    return [change for change in considered if change]
