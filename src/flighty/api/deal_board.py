"""Deals as the web interface lists them, each with its flight and a cheaper nearby airport."""

from dataclasses import dataclass
from operator import attrgetter

from flighty.api import schemas
from flighty.api.decoration import destination_place, shown, ticket
from flighty.app import App
from flighty.clock import today
from flighty.db import value_rows
from flighty.db.rows import Deal
from flighty.geo.groups import enabled_airports
from flighty.links import booking_link
from flighty.travel_windows import is_travel_time, parse_windows
from flighty.trip import ONE_WAY, ROUND_TRIP, Trip

DEALS_WITH_FLIGHT = (
    f"SELECT {Deal.columns('deal')}, fare.duration_min, "
    "COALESCE(fare.t_depart, '') AS t_depart, "
    "COALESCE(fare.flight_numbers, '') AS flight_numbers, COALESCE(fare.link, '') AS link "
    "FROM deal LEFT JOIN fare ON fare.origin = deal.origin "
    "AND fare.destination = deal.destination AND fare.depart_date = deal.depart_date "
    "AND fare.return_date = deal.return_date "
    "WHERE CASE ? WHEN 'active' THEN deal.state != 'expired' "
    "WHEN 'expired' THEN deal.state = 'expired' ELSE 1 END "
    "ORDER BY deal.state = 'expired', deal.expired_at DESC, deal.tier = 'mistake' DESC, deal.z, "
    "deal.id LIMIT ?"
)
CHEAPEST_FROM_HOME = (
    "WITH home(origin) AS (VALUES {home}), place(destination) AS (VALUES {places}), "
    f"kind(kind, is_one_way) AS (VALUES ('{ONE_WAY}', 1), ('{ROUND_TRIP}', 0)) "
    "SELECT fare.origin, fare.destination, fare.depart_date, fare.return_date, fare.price, "
    "fare.link, kind.kind FROM home CROSS JOIN place CROSS JOIN kind "
    "JOIN fare ON fare.origin = home.origin AND fare.destination = place.destination "
    "AND (fare.depart_date, fare.return_date) = ("
    "SELECT depart_date, return_date FROM fare AS cheap INDEXED BY fare_live_price "
    "WHERE cheap.origin = home.origin AND cheap.destination = place.destination "
    "AND cheap.state = 'live' AND cheap.depart_date >= ? "
    "AND (cheap.return_date = '') = kind.is_one_way ORDER BY cheap.price LIMIT 1)"
)


@dataclass(frozen=True)
class DealWithFlight(Deal):
    """A deal beside the flight of its stored fare, which is blank once the fare is gone."""

    duration_min: int | None
    t_depart: str
    flight_numbers: str
    link: str


@dataclass(frozen=True)
class HomeFare:
    """The cheapest live fare of one kind from one home airport to one destination."""

    origin: str
    destination: str
    depart_date: str
    return_date: str
    price: float
    link: str
    kind: str


NearbyFares = dict[tuple[str, str], list[HomeFare]]


def deal_board(app: App, state: str, limit: int) -> list[schemas.Deal]:
    deals = app.db.select(DealWithFlight, DEALS_WITH_FLIGHT, (state, limit))
    nearby = _cheapest_from_home(app, deals)
    windows = parse_windows(app.settings.get("travel.windows"))
    return [
        _listed(app, deal, nearby, is_travel_time=is_travel_time(deal.trip, windows))
        for deal in deals
    ]


def _listed(
    app: App, deal: DealWithFlight, nearby: NearbyFares, *, is_travel_time: bool
) -> schemas.Deal:
    return shown(
        schemas.Deal,
        deal,
        ticket(app, deal.trip, deal.carrier, deal.link),
        destination_place(app, deal.destination),
        cheaper_nearby=_cheaper_nearby(app, deal, nearby),
        is_travel_time=is_travel_time,
    )


def _cheapest_from_home(app: App, deals: list[DealWithFlight]) -> NearbyFares:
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


def _cheaper_nearby(
    app: App, deal: DealWithFlight, nearby: NearbyFares
) -> schemas.CheaperNearby | None:
    """The cheapest live fare to the same place from another home airport, when it costs less."""
    same_trip = nearby.get((deal.destination, deal.trip.kind), [])
    cheaper = [fare for fare in same_trip if fare.origin != deal.origin and fare.price < deal.price]
    best = min(cheaper, key=attrgetter("price"), default=None)
    if best is None:
        return None
    trip = Trip(best.origin, best.destination, best.depart_date, best.return_date)
    return shown(schemas.CheaperNearby, best, link=booking_link(best.link, trip, app.currency))
