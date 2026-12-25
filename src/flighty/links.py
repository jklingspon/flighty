"""Google Flights links: the results of a search, or one flight chosen from them."""

from fli.models import (
    FlightResult,
    FlightSearchFilters,
    FlightSegment,
    MaxStops,
    PassengerInfo,
    SeatType,
    TripType,
)
from fli.search._tfs import build_tfs

from flighty.trip import Trip

SEARCH_PAGE = "https://www.google.com/travel/flights"
BOOKING_PAGE = "https://www.google.com/travel/flights/booking"
LANGUAGE = "en"
COUNTRY = "US"


def booking_link(stored_link: str, trip: Trip, currency: str) -> str:
    """The link stored with the trip's flights when there is one, and its search otherwise."""
    return stored_link or search_link(trip, currency)


def search_link(trip: Trip, currency: str) -> str:
    """Opens the search results for the trip's route, dates and cabin."""
    return _link(SEARCH_PAGE, _trip_filters(trip), currency)


def flight_link(filters: FlightSearchFilters, flight: FlightResult, currency: str) -> str:
    """Opens the flight for booking on a one-way, and the choice of return flights otherwise."""
    outbound, *later = filters.flight_segments
    chosen = outbound.model_copy(update={"selected_flight": flight})
    pinned = filters.model_copy(update={"flight_segments": [chosen, *later]})
    return _link(SEARCH_PAGE if later else BOOKING_PAGE, pinned, currency)


def _link(page: str, filters: FlightSearchFilters, currency: str) -> str:
    """The encoder is private to fli, whose release is pinned, and this is its only caller."""
    return f"{page}?tfs={build_tfs(filters)}&hl={LANGUAGE}&gl={COUNTRY}&curr={currency}"


def _trip_filters(trip: Trip) -> FlightSearchFilters:
    """Built without validation, which rejects past dates and airports unknown to fli."""
    segments = [_segment(trip.origin, trip.destination, trip.depart_date)]
    if trip.return_date:
        segments.append(_segment(trip.destination, trip.origin, trip.return_date))
    return FlightSearchFilters.model_construct(
        trip_type=TripType.ROUND_TRIP if trip.return_date else TripType.ONE_WAY,
        passenger_info=PassengerInfo(adults=1),
        flight_segments=segments,
        stops=MaxStops.ANY,
        seat_type=SeatType[trip.cabin.upper()],
    )


def _segment(source: str, target: str, travel_date: str) -> FlightSegment:
    return FlightSegment.model_construct(
        departure_airport=[[source, 0]],
        arrival_airport=[[target, 0]],
        travel_date=travel_date,
        selected_flight=None,
    )
