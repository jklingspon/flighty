"""For each destination group, complete trips out and back with one total price each."""

import math

from flighty.analysis.group_best import group_bests
from flighty.api import schemas
from flighty.api.decoration import city_of
from flighty.app import App
from flighty.bags import carry_on_fee
from flighty.clock import nights_between
from flighty.db.rows import Fare, WayBack
from flighty.geo.zones import departure_zone
from flighty.links import booking_link
from flighty.providers.google import airline_name
from flighty.scan import way_back
from flighty.trip import Trip

ROUND_TRIP_TICKET = "round trip"
TWO_ONE_WAYS = "2 one-ways"


def best_now_board(app: App) -> list[schemas.GroupBest]:
    board = []
    for best in group_bests(app.db, app.index):
        trips = [_round_trip_ticket(app, best.round_trip), _two_one_ways(app, best.one_way)]
        priced = sorted((trip for trip in trips if trip), key=_total_or_last)
        board.append(schemas.GroupBest(group=best.group, trips=priced))
    return board


def _total_or_last(trip: schemas.CompleteTrip) -> float:
    return trip.total + trip.bag_fees if trip.back else math.inf


def _round_trip_ticket(app: App, fare: Fare | None) -> schemas.CompleteTrip | None:
    if fare is None:
        return None
    way_out = Trip(fare.origin, fare.destination, fare.depart_date)
    way_home = Trip(fare.destination, fare.origin, fare.return_date)
    return schemas.CompleteTrip(
        kind=ROUND_TRIP_TICKET,
        total=fare.price,
        typical=fare.expected,
        out=_leg(way_out, t_depart=fare.t_depart, flight_numbers=fare.flight_numbers),
        back=_leg(way_home),
        nights=fare.trip.nights,
        airlines=airline_name(fare.carrier),
        bag_fees=carry_on_fee(fare.carrier, fare.return_date),
        seen_at=fare.last_seen,
        link=booking_link(fare.link, fare.trip),
        city=city_of(app, fare.destination),
    )


def _two_one_ways(app: App, fare: Fare | None) -> schemas.CompleteTrip | None:
    """The best one-way out joined with the cheapest known one-way home, when one is known."""
    if fare is None:
        return None
    out = _own_ticket(fare)
    trip = schemas.CompleteTrip(
        kind=TWO_ONE_WAYS,
        total=fare.price,
        typical=None,
        out=out,
        back=None,
        nights=None,
        airlines=airline_name(fare.carrier),
        bag_fees=carry_on_fee(fare.carrier, ""),
        seen_at=fare.last_seen,
        link=out.link,
        city=city_of(app, fare.destination),
    )
    home = way_back.cheapest_after(app.db, fare.destination, fare.depart_date)
    return _joined_with_way_home(trip, home) if home else trip


def _joined_with_way_home(trip: schemas.CompleteTrip, home: WayBack) -> schemas.CompleteTrip:
    back = _own_ticket(home)
    airlines = dict.fromkeys([trip.airlines, airline_name(home.carrier)])
    joined = {
        "total": trip.total + home.price,
        "back": back,
        "nights": nights_between(trip.out.date, home.back_date),
        "airlines": ", ".join(airlines),
        "bag_fees": trip.bag_fees + carry_on_fee(home.carrier, ""),
        "seen_at": min(trip.seen_at, home.searched_at),
    }
    return trip.model_copy(update=joined)


def _own_ticket(flown: Fare | WayBack) -> schemas.TripLeg:
    """A direction flown on a ticket of its own, which has a price and may have a stored link."""
    leg = _leg(flown.trip, flown.t_depart, flown.flight_numbers, flown.link)
    return leg.model_copy(update={"price": flown.price})


def _leg(
    one_way: Trip, t_depart: str = "", flight_numbers: str = "", stored_link: str = ""
) -> schemas.TripLeg:
    return schemas.TripLeg(
        origin=one_way.origin,
        destination=one_way.destination,
        date=one_way.depart_date,
        t_depart=t_depart,
        zone=departure_zone(one_way.origin, one_way.depart_date),
        flight_numbers=flight_numbers,
        link=booking_link(stored_link, one_way),
    )
