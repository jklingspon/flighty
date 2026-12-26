"""Round trips from other gateways, priced together with the flight from home that reaches them.

The two tickets are separate, so a night is spent at the gateway in each direction.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from operator import attrgetter

from flighty.app import App
from flighty.clock import SECONDS_PER_DAY, days_from_today, days_later, now
from flighty.db import Database, placeholders, upsert_into
from flighty.db.rows import Fare, GatewayFare
from flighty.geo.groups import enabled_airports
from flighty.providers import Quote, SearchRequest, cheapest
from flighty.providers.google import MAX_AIRPORTS_PER_SIDE
from flighty.scan import jobs
from flighty.scan.jobs import FinishedSearch
from flighty.trip import ROUND_TRIP

GATEWAY_TAG = "gateway:"
GATEWAY_PRIORITY = 3.3
TICKET, LEG = "ticket", "leg"
NIGHTS_AT_GATEWAY = 1
TRIPS_PER_ROUND = 3
MIN_SAVING_USD = 75
MIN_SAVING_RATIO = 0.15
REPRICE_AFTER_S = SECONDS_PER_DAY
FORGET_AFTER_S = 3 * SECONDS_PER_DAY
STORE_SWEPT = upsert_into(
    GatewayFare.TABLE,
    ("gateway", "destination", "depart_date", "return_date", "swept_price", "seen_at"),
    key=("gateway", "destination", "depart_date", "return_date"),
)
STORE_PART = {
    TICKET: (
        "UPDATE gateway_fare SET price = :price, carrier = :carrier, link = :link, "
        "searched_at = :searched_at WHERE id = :id"
    ),
    LEG: (
        "UPDATE gateway_fare SET leg_price = :price, leg_origin = :origin, "
        "leg_carrier = :carrier, leg_link = :link, searched_at = :searched_at WHERE id = :id"
    ),
}


@dataclass(frozen=True)
class GatewayTrip:
    """A fare from a gateway beside the cheapest round trip from home to the same place."""

    fare: GatewayFare
    home: Fare
    total: float

    @property
    def saving(self) -> float:
        return self.home.price - self.total

    @property
    def is_worthwhile(self) -> bool:
        return self.saving >= max(MIN_SAVING_USD, self.home.price * MIN_SAVING_RATIO)


def gateways(app: App) -> list[str]:
    """The configured gateways that are no home airport, once there is a home to reach them from."""
    home = _home(app)
    if not home:
        return []
    configured = app.settings.get("positioning.gateways").split(",")
    codes = [code.strip().upper() for code in configured]
    return [code for code in codes if code in app.index and code not in home]


def store_sweep(app: App, quotes: Iterable[Quote]) -> None:
    seen_at = now()
    swept = [
        {
            "gateway": quote.origin,
            "destination": quote.destination,
            "depart_date": quote.depart_date,
            "return_date": quote.return_date,
            "swept_price": quote.price,
            "seen_at": seen_at,
        }
        for quote in quotes
        if quote.return_date and quote.destination in app.index
    ]
    app.db.executemany(STORE_SWEPT, swept)


def beating_home(app: App, quotes: list[Quote]) -> list[Quote]:
    """The quotes that undercut home even after the usual price of reaching their gateway."""
    home_fares = _cheapest_from_home(app)
    leg_prices = _usual_leg_prices(app)
    return [
        quote
        for quote in quotes
        if quote.destination in home_fares
        and quote.price + leg_prices[quote.origin] < home_fares[quote.destination].price
    ]


def advance(app: App) -> int:
    """Queues live searches of both tickets for the trips that promise the largest savings."""
    promising = _promising_trips(app)[:TRIPS_PER_ROUND]
    return sum(_enqueue_parts(app, trip.fare) for trip in promising)


def record(db: Database, search: FinishedSearch) -> None:
    """Stores the live price of one ticket, or that there is none for its dates."""
    if not search.tag.startswith(GATEWAY_TAG):
        return
    fare_id, part = search.tag.removeprefix(GATEWAY_TAG).split("|")
    best = cheapest(search.quotes)
    found = {
        "id": int(fare_id),
        "price": best.price if best else None,
        "origin": best.origin if best else "",
        "carrier": best.carrier if best else None,
        "link": best.link if best else "",
        "searched_at": now(),
    }
    db.execute(STORE_PART[part], found)


def is_gateway_ticket(tag: str) -> bool:
    return tag.startswith(GATEWAY_TAG) and tag.endswith(TICKET)


def worthwhile_trips(app: App) -> list[GatewayTrip]:
    """Trips with two live prices that clearly beat the cheapest fare from home."""
    home_fares = _cheapest_from_home(app)
    trips = [
        GatewayTrip(fare, home_fares[fare.destination], fare.price + fare.leg_price)
        for fare in _upcoming(app.db)
        if fare.price and fare.leg_price and fare.destination in home_fares
    ]
    return _largest_savings(trips)


def forget_stale(db: Database) -> None:
    """Drops fares that no sweep has seen for days or whose departure is too close."""
    db.execute(
        "DELETE FROM gateway_fare WHERE seen_at < ? OR depart_date < ?",
        (now() - FORGET_AFTER_S, _first_departure()),
    )


def leg_out_date(fare: GatewayFare) -> str:
    return days_later(fare.depart_date, -NIGHTS_AT_GATEWAY)


def leg_back_date(fare: GatewayFare) -> str:
    return days_later(fare.return_date, NIGHTS_AT_GATEWAY)


def _home(app: App) -> list[str]:
    return enabled_airports(app.db, app.index, "origin")


def _first_departure() -> str:
    return days_from_today(NIGHTS_AT_GATEWAY + 1).isoformat()


def _upcoming(db: Database) -> list[GatewayFare]:
    return db.select(
        GatewayFare,
        f"SELECT {GatewayFare.columns()} FROM gateway_fare WHERE depart_date >= ?",
        (_first_departure(),),
    )


def _cheapest_from_home(app: App) -> dict[str, Fare]:
    """The cheapest live round trip to each destination, on any dates and from any home airport."""
    home = _home(app)
    fares = app.db.select(
        Fare,
        f"SELECT {Fare.columns()} FROM (SELECT *, ROW_NUMBER() OVER "
        "(PARTITION BY destination ORDER BY price) AS price_rank FROM fare "
        f"WHERE origin IN ({placeholders(home)}) AND return_date != '' AND state = 'live') "
        "WHERE price_rank = 1",
        home,
    )
    return {fare.destination: fare for fare in fares}


def _usual_leg_prices(app: App) -> dict[str, float]:
    """The typical round trip to each gateway from the home airport it is cheapest from."""
    home = _home(app)
    return {
        gateway: min(app.scorer.expected_price(origin, gateway, ROUND_TRIP) for origin in home)
        for gateway in gateways(app)
    }


def _promising_trips(app: App) -> list[GatewayTrip]:
    home_fares = _cheapest_from_home(app)
    leg_prices = _usual_leg_prices(app)
    trips = [
        GatewayTrip(fare, home_fares[fare.destination], fare.swept_price + leg_prices[fare.gateway])
        for fare in _upcoming(app.db)
        if fare.gateway in leg_prices and fare.destination in home_fares
    ]
    searched_before = now() - REPRICE_AFTER_S
    return [trip for trip in _largest_savings(trips) if trip.fare.searched_at < searched_before]


def _largest_savings(trips: list[GatewayTrip]) -> list[GatewayTrip]:
    """The best worthwhile trip to each destination, the largest saving first."""
    by_destination: dict[str, GatewayTrip] = {}
    for trip in sorted(trips, key=attrgetter("saving"), reverse=True):
        if trip.is_worthwhile:
            by_destination.setdefault(trip.fare.destination, trip)
    return list(by_destination.values())


def _enqueue_parts(app: App, fare: GatewayFare) -> int:
    max_stops = app.settings.get("trip.max_stops")
    gateway = (fare.gateway,)
    home = tuple(_home(app)[:MAX_AIRPORTS_PER_SIDE])
    requests = {
        TICKET: SearchRequest(
            gateway, (fare.destination,), fare.depart_date, fare.return_date, max_stops
        ),
        LEG: SearchRequest(home, gateway, leg_out_date(fare), leg_back_date(fare), max_stops),
    }
    queued = 0
    for part, request in requests.items():
        tag = f"{GATEWAY_TAG}{fare.id}|{part}"
        if not jobs.is_queued(app.db, tag):
            jobs.enqueue_search(app.db, request, GATEWAY_PRIORITY, tag)
            queued += 1
    return queued
