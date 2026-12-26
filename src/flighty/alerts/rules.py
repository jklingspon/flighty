"""Watch rules: trips wanted at or below a price, matched against confirmed quotes."""

from dataclasses import dataclass

from flighty.alerts.trip_limits import NO_LIMITS, TripLimits, limits_of
from flighty.bags import price_with_bag
from flighty.clock import nights_between, now, today
from flighty.db import Database, insert_into, named, set_to_inserted
from flighty.db.rows import StoredRule
from flighty.geo import AirportIndex
from flighty.geo.groups import resolve_spec
from flighty.providers import LIVE_SOURCE, Quote
from flighty.trip import ONE_WAY, ROUND_TRIP

BETTER_PRICE_RATIO = 0.97
ANY_TRIP = "any"
TRIPS = (ANY_TRIP, ROUND_TRIP, ONE_WAY)
MATCH_KEY = ("rule_id", "origin", "destination", "depart_date", "return_date")
MATCH_FLIGHT = (
    "price",
    "stops",
    "carrier",
    "duration_min",
    "via",
    "cabin",
    "t_depart",
    "flight_numbers",
    "link",
    "found_at",
)
RECORD_MATCH = (
    f"{insert_into('rule_match', (*MATCH_KEY, *MATCH_FLIGHT, 'alerted_price'))} "
    f"ON CONFLICT({', '.join(MATCH_KEY)}) DO UPDATE SET {set_to_inserted(MATCH_FLIGHT)}, "
    "alerted_price = COALESCE(excluded.alerted_price, alerted_price)"
)
BEST_ANNOUNCED = (
    "SELECT MIN(alerted_price) FROM rule_match WHERE rule_id = :rule_id "
    "AND destination = :destination AND (return_date = '') = (:return_date = '') "
    "AND substr(depart_date, 1, 7) = substr(:depart_date, 1, 7)"
)
FORGET_MATCH = (
    "DELETE FROM rule_match WHERE rule_id = :rule_id AND origin = :origin "
    "AND destination = :destination AND depart_date = :depart_date "
    "AND return_date = :return_date"
)


@dataclass(frozen=True)
class WatchRule:
    id: int
    name: str
    origins: frozenset[str]
    destinations: frozenset[str]
    trip: str
    depart_from: str
    depart_to: str
    min_nights: int
    max_nights: int
    max_price: float
    max_stops: int
    limits: TripLimits = NO_LIMITS

    def matches(self, quote: Quote) -> bool:
        return (
            self._covers_route(quote)
            and self.allows_dates(quote.depart_date, quote.return_date)
            and self.limits.allow_flight(quote)
            and self._accepts(quote)
        )

    def allows_dates(self, depart_date: str, return_date: str) -> bool:
        too_early = bool(self.depart_from) and depart_date < self.depart_from
        too_late = bool(self.depart_to) and depart_date > self.depart_to
        if too_early or too_late or not self.limits.allow_dates(depart_date, return_date):
            return False
        nights = nights_between(depart_date, return_date) if return_date else self.min_nights
        return self.min_nights <= nights <= self.max_nights

    def _covers_route(self, quote: Quote) -> bool:
        on_route = quote.origin in self.origins and quote.destination in self.destinations
        return on_route and self.trip in (ANY_TRIP, quote.kind)

    def _accepts(self, quote: Quote) -> bool:
        few_enough_stops = quote.stops is None or quote.stops <= self.max_stops
        return self.limits.price_of(quote) <= self.max_price and few_enough_stops


@dataclass(frozen=True)
class Match:
    """A confirmed quote that beats what was announced for its rule before."""

    rule: WatchRule
    quote: Quote


def load_rules(db: Database, index: AirportIndex) -> list[WatchRule]:
    stored = db.select(
        StoredRule, f"SELECT {StoredRule.columns()} FROM watch_rule WHERE enabled = 1"
    )
    return [_resolved(index, rule) for rule in stored]


def new_matches(db: Database, rules: list[WatchRule], quotes: list[Quote]) -> list[Match]:
    """Stores what confirmed quotes say about each rule and returns the matches to announce."""
    cheapest_first = sorted(quotes, key=price_with_bag)
    confirmed = [quote for quote in cheapest_first if quote.source == LIVE_SOURCE]
    announcements = []
    with db.transaction():
        for rule in rules:
            for quote in confirmed:
                if not rule.matches(quote):
                    _forget(db, rule, quote)
                elif _record(db, rule, quote):
                    announcements.append(Match(rule, quote))
    return announcements


def unconfirmed_matches(rules: list[WatchRule], quotes: list[Quote]) -> list[Quote]:
    unconfirmed = [quote for quote in quotes if quote.source != LIVE_SOURCE]
    return [quote for quote in unconfirmed if any(rule.matches(quote) for rule in rules)]


def forget_departed(db: Database) -> None:
    db.execute("DELETE FROM rule_match WHERE depart_date < ?", (today().isoformat(),))


def _resolved(index: AirportIndex, stored: StoredRule) -> WatchRule:
    return WatchRule(
        id=stored.id,
        name=stored.name,
        origins=frozenset(resolve_spec(index, stored.origins).airports),
        destinations=frozenset(resolve_spec(index, stored.destinations).airports),
        trip=stored.trip,
        depart_from=stored.depart_from,
        depart_to=stored.depart_to,
        min_nights=stored.min_nights,
        max_nights=stored.max_nights,
        max_price=stored.max_price,
        max_stops=stored.max_stops,
        limits=limits_of(stored),
    )


def _record(db: Database, rule: WatchRule, quote: Quote) -> bool:
    """True when the price beats those announced for like trips in the same month."""
    best_announced = db.scalar(BEST_ANNOUNCED, named(quote) | {"rule_id": rule.id})
    is_news = best_announced is None or quote.price < best_announced * BETTER_PRICE_RATIO
    found = {
        "rule_id": rule.id,
        "found_at": now(),
        "alerted_price": quote.price if is_news else None,
    }
    db.execute(RECORD_MATCH, named(quote) | found)
    return is_news


def _forget(db: Database, rule: WatchRule, quote: Quote) -> None:
    db.execute(FORGET_MATCH, named(quote) | {"rule_id": rule.id})
