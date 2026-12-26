"""Deals as the web interface lists them, each with its flight and a cheaper nearby airport."""

from dataclasses import dataclass

from flighty.analysis.deals import SELECT_DEAL
from flighty.api import schemas
from flighty.api.decoration import destination_place, shown, ticket
from flighty.app import App
from flighty.bags import price_with_bag
from flighty.clock import today
from flighty.db import value_rows
from flighty.db.rows import Deal
from flighty.geo.groups import enabled_airports
from flighty.links import booking_link
from flighty.travel_windows import is_travel_time, parse_windows
from flighty.trip import ONE_WAY, ROUND_TRIP, Trip

LISTED_DEALS = (
    f"{SELECT_DEAL} WHERE CASE ? WHEN 'active' THEN state != 'expired' "
    "WHEN 'expired' THEN state = 'expired' ELSE 1 END "
    "ORDER BY state = 'expired', expired_at DESC, tier = 'mistake' DESC, z, id LIMIT ?"
)
CHEAPEST_FROM_HOME = (
    "WITH home(origin) AS (VALUES {home}), place(destination) AS (VALUES {places}), "
    f"kind(kind, is_one_way) AS (VALUES ('{ONE_WAY}', 1), ('{ROUND_TRIP}', 0)) "
    "SELECT fare.origin, fare.destination, fare.depart_date, fare.return_date, fare.price, "
    "fare.carrier, fare.link, kind.kind FROM home CROSS JOIN place CROSS JOIN kind "
    "JOIN fare ON fare.origin = home.origin AND fare.destination = place.destination "
    "AND (fare.depart_date, fare.return_date) = ("
    "SELECT depart_date, return_date FROM fare AS cheap INDEXED BY fare_live_price "
    "WHERE cheap.origin = home.origin AND cheap.destination = place.destination "
    "AND cheap.state = 'live' AND cheap.depart_date >= ? "
    "AND (cheap.return_date = '') = kind.is_one_way ORDER BY cheap.price LIMIT 1)"
)


@dataclass(frozen=True)
class HomeFare:
    """The cheapest live fare of one kind from one home airport to one destination."""

    origin: str
    destination: str
    depart_date: str
    return_date: str
    price: float
    carrier: str | None
    link: str
    kind: str


NearbyFares = dict[tuple[str, str], list[HomeFare]]


def deal_board(app: App, state: str, limit: int) -> list[schemas.Deal]:
    deals = app.db.select(Deal, LISTED_DEALS, (state, limit))
    nearby = _cheapest_from_home(app, deals)
    windows = parse_windows(app.settings.get("travel.windows"))
    return [
        _listed(app, deal, nearby, is_travel_time=is_travel_time(deal.trip, windows))
        for deal in deals
    ]


def _listed(app: App, deal: Deal, nearby: NearbyFares, *, is_travel_time: bool) -> schemas.Deal:
    return shown(
        schemas.Deal,
        deal,
        ticket(app, deal.trip, deal.carrier, deal.link),
        destination_place(app, deal.destination),
        cheaper_nearby=_cheaper_nearby(app, deal, nearby),
        is_travel_time=is_travel_time,
    )


def _cheapest_from_home(app: App, deals: list[Deal]) -> NearbyFares:
    """Each home airport's cheapest live fare to the deals' destinations, by place and kind."""
    origins = [(origin,) for origin in enabled_airports(app.db, app.index, "origin")]
    destinations = [(destination,) for destination in sorted({deal.destination for deal in deals})]
    if not origins or not destinations:
        return {}
    home_and_places = [code for (code,) in origins + destinations]
    fares = app.db.select(
        HomeFare,
        CHEAPEST_FROM_HOME.format(home=value_rows(origins), places=value_rows(destinations)),
        (*home_and_places, today().isoformat()),
    )
    nearby: NearbyFares = {}
    for fare in fares:
        nearby.setdefault((fare.destination, fare.kind), []).append(fare)
    return nearby


def _cheaper_nearby(app: App, deal: Deal, nearby: NearbyFares) -> schemas.CheaperNearby | None:
    """The cheapest live fare to the same place from another home airport, when it costs less."""
    same_trip = nearby.get((deal.destination, deal.trip.kind), [])
    elsewhere = [fare for fare in same_trip if fare.origin != deal.origin]
    cheaper = [fare for fare in elsewhere if price_with_bag(fare) < price_with_bag(deal)]
    best = min(cheaper, key=price_with_bag, default=None)
    if best is None:
        return None
    trip = Trip(best.origin, best.destination, best.depart_date, best.return_date)
    return shown(schemas.CheaperNearby, best, link=booking_link(best.link, trip, app.currency))
