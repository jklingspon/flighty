"""Fields the web interface shows beside a stored row: airline, nights, link, bag fee and place."""

from dataclasses import asdict
from typing import Any

from pydantic import BaseModel

from flighty.api import schemas
from flighty.app import App
from flighty.bags import carry_on_fee
from flighty.geo.zones import departure_zone
from flighty.links import booking_link
from flighty.providers.google import airline_name
from flighty.trip import Trip


def shown[View: BaseModel](
    view: type[View], row: object, *parts: BaseModel, **computed: Any
) -> View:
    """The row as the response model, with the parts and computed fields laid over it."""
    fields = asdict(row) | computed
    for part in parts:
        fields |= part.model_dump(exclude_unset=True)
    return view(**fields)


def ticket(trip: Trip, carrier: str | None = None, stored_link: str = "") -> schemas.Ticket:
    return schemas.Ticket(
        airline=airline_name(carrier),
        nights=trip.nights,
        link=booking_link(stored_link, trip),
        bag_fee=carry_on_fee(carrier, trip.return_date),
        zone=departure_zone(trip.origin, trip.depart_date),
    )


def destination_place(app: App, iata: str) -> schemas.DestinationPlace:
    airport = app.index.get(iata)
    if airport is None:
        return schemas.DestinationPlace()
    return schemas.DestinationPlace(
        city=airport.city,
        country=airport.country,
        continent=airport.continent,
        lat=airport.lat,
        lon=airport.lon,
    )


def place(app: App, iata: str) -> schemas.Place:
    airport = app.index.get(iata)
    if airport is None:
        return schemas.Place(iata=iata)
    return schemas.Place(
        iata=iata,
        name=airport.name,
        city=airport.city,
        country=airport.country,
        lat=airport.lat,
        lon=airport.lon,
    )


def city_of(app: App, iata: str) -> str:
    airport = app.index.get(iata)
    return airport.city if airport else iata
