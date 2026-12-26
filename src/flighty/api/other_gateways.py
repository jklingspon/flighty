"""Round trips from other gateways that beat every fare from home."""

from flighty.api import schemas
from flighty.api.decoration import destination_place, ticket
from flighty.app import App
from flighty.scan import positioning
from flighty.scan.positioning import GatewayTrip
from flighty.trip import Trip


def gateway_board(app: App) -> list[schemas.GatewayTrip]:
    return [_shown(app, trip) for trip in positioning.worthwhile_trips(app)]


def _shown(app: App, trip: GatewayTrip) -> schemas.GatewayTrip:
    fare, home = trip.fare, trip.home
    place = destination_place(app, fare.destination)
    ticketed = ticket(app, fare.trip, fare.carrier, fare.link)
    return schemas.GatewayTrip(
        gateway=fare.gateway,
        destination=fare.destination,
        city=place.city or fare.destination,
        country=place.country or "",
        depart_date=fare.depart_date,
        return_date=fare.return_date,
        nights=ticketed.nights,
        price=fare.price,
        airline=ticketed.airline,
        link=ticketed.link,
        leg=_leg(app, trip),
        total=trip.total,
        saving=trip.saving,
        from_home=schemas.HomeFare(
            origin=home.origin,
            depart_date=home.depart_date,
            return_date=home.return_date,
            price=home.price,
        ),
    )


def _leg(app: App, trip: GatewayTrip) -> schemas.GatewayLeg:
    fare = trip.fare
    out_date, back_date = positioning.leg_out_date(fare), positioning.leg_back_date(fare)
    leg = Trip(fare.leg_origin, fare.gateway, out_date, back_date)
    ticketed = ticket(app, leg, fare.leg_carrier, fare.leg_link)
    return schemas.GatewayLeg(
        origin=fare.leg_origin,
        depart_date=out_date,
        return_date=back_date,
        price=fare.leg_price,
        airline=ticketed.airline,
        link=ticketed.link,
    )
