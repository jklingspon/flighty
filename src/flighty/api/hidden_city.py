"""Hidden-city fares, alone and paired with a way home."""

from dataclasses import dataclass

from flighty.api import schemas
from flighty.api.decoration import shown
from flighty.app import App
from flighty.clock import today
from flighty.db.rows import Skiplag
from flighty.geo.zones import departure_zone
from flighty.providers.google import airline_name
from flighty.scan import hidden_trips
from flighty.scan.hidden_trips import HiddenCityTrip

HIDDEN_SHOWN = 8
HIDDEN_MIN_SAVING_USD = 50
HIDDEN_MIN_SAVING_RATIO = 0.3
SKIPLAGS_WITH_SAVING = (
    f"SELECT {Skiplag.columns()}, 1 - price / direct_price AS saving FROM skiplag "
    "WHERE depart_date >= ?"
)


@dataclass(frozen=True)
class SkiplagSaving(Skiplag):
    """A hidden-city fare with the share of the direct price it saves."""

    saving: float


def skiplag_board(app: App, limit: int) -> list[schemas.HiddenCityFare]:
    fares = app.db.select(
        SkiplagSaving,
        f"{SKIPLAGS_WITH_SAVING} ORDER BY saving DESC LIMIT ?",
        (today().isoformat(), limit),
    )
    return [_one_way(app, fare) for fare in fares]


def hidden_city_board(app: App) -> schemas.HiddenCityBoard:
    """Hidden-city trips that beat a round trip, and the one-ways that save the most."""
    trips = hidden_trips.worthwhile_trips(app.db)[:HIDDEN_SHOWN]
    fares = app.db.select(
        SkiplagSaving,
        f"{SKIPLAGS_WITH_SAVING} AND direct_price - price >= ? AND price <= direct_price * ? "
        "ORDER BY direct_price - price DESC LIMIT ?",
        (today().isoformat(), HIDDEN_MIN_SAVING_USD, 1 - HIDDEN_MIN_SAVING_RATIO, HIDDEN_SHOWN),
    )
    return schemas.HiddenCityBoard(
        trips=[_trip(app, trip) for trip in trips],
        one_ways=[_one_way(app, fare) for fare in fares],
    )


def _one_way(app: App, fare: SkiplagSaving) -> schemas.HiddenCityFare:
    return shown(schemas.HiddenCityFare, fare, _hidden_city(app, fare))


def _trip(app: App, trip: HiddenCityTrip) -> schemas.HiddenCityTrip:
    return shown(
        schemas.HiddenCityTrip,
        trip,
        _hidden_city(app, trip),
        return_date=trip.return_date,
        back_airline=airline_name(trip.back_carrier),
        back_zone=departure_zone(trip.back_origin, trip.return_date),
    )


def _hidden_city(app: App, fare: Skiplag) -> schemas.HiddenCity:
    airport = app.index.get(fare.hidden_destination)
    return schemas.HiddenCity(
        airline=airline_name(fare.carrier),
        city=airport.city if airport else fare.hidden_destination,
        country=airport.country if airport else "",
    )
