"""Google Flights through the fli library's page and Explore transports."""

from collections.abc import Callable
from enum import Enum
from functools import partial
from itertools import pairwise

from fli.models import (
    Airline,
    Airport,
    ExploreRegion,
    ExploreSearchFilters,
    FlightSearchFilters,
    FlightSegment,
    LayoverRestrictions,
    MaxStops,
    PassengerInfo,
    SeatType,
    TripType,
)
from fli.models.google_flights.base import FlightLeg, FlightResult
from fli.models.google_flights.explore import ExploreDestination
from fli.search import SearchExplore, SearchFlights
from fli.search.exceptions import (
    SearchClientError,
    SearchHTTPError,
    SearchParseError,
    SearchRejectedError,
)

from flighty.clock import SECONDS_PER_MINUTE
from flighty.links import COUNTRY, LANGUAGE, flight_link
from flighty.providers import (
    LIVE_SOURCE,
    ExploreRequest,
    Findings,
    PriceInsight,
    ProviderBlockedError,
    ProviderError,
    Quote,
    SearchRequest,
    cheapest_only,
)

SOURCE = LIVE_SOURCE
EXPLORE_SOURCE = "google-explore"
MAX_AIRPORTS_PER_SIDE = 7
AIRLINE_NAME_OVERRIDES = {"LH": "Lufthansa", "multi": "Multiple airlines"}
BLOCKING_STATUS_CODES = {403, 429}
FAILED_PRECONDITION = 9
INSIGHT_PART = 5
CLOCK_FORMAT = "%H:%M"
MILLIS_PER_SECOND = 1000
REGIONS = {
    "anywhere": ExploreRegion.ANYWHERE,
    "EU": ExploreRegion.EUROPE,
    "AS": ExploreRegion.ASIA,
    "AF": ExploreRegion.AFRICA,
    "NA": ExploreRegion.NORTH_AMERICA,
    "SA": ExploreRegion.SOUTH_AMERICA,
    "OC": ExploreRegion.OCEANIA,
}
SEATS = {
    "economy": SeatType.ECONOMY,
    "premium_economy": SeatType.PREMIUM_ECONOMY,
    "business": SeatType.BUSINESS,
    "first": SeatType.FIRST,
}
STOP_LIMITS = {
    0: MaxStops.NON_STOP,
    1: MaxStops.ONE_STOP_OR_FEWER,
    2: MaxStops.TWO_OR_FEWER_STOPS,
}


class _PayloadKeepingSearch(SearchFlights):
    """Keeps the page payload, which the library passes only to its session hook."""

    payload: list | None = None

    def flights(self, filters: FlightSearchFilters, **locale: str) -> list[FlightResult]:
        return self._fetch_flights(filters, capture_session=True, **locale) or []

    def _capture_session_id(self, inner: list) -> None:
        self.payload = inner
        super()._capture_session_id(inner)


class GoogleFlights:
    name = SOURCE

    def __init__(self, currency: str = "USD") -> None:
        self._currency = currency

    def explore(self, request: ExploreRequest) -> list[Quote]:
        search = partial(SearchExplore().search, _explore_filters(request), **self._locale())
        result = _guarded(search, parse_failure=ProviderError, rejection=ProviderError)
        priced = [found for found in result.destinations if _is_priced(found)]
        return [_explore_quote(request, found) for found in priced]

    def search(self, request: SearchRequest) -> list[Quote]:
        quotes, _ = self._search(request)
        return quotes

    def cheapest(self, request: SearchRequest) -> Findings:
        """The one reliable quote of a search, with Google's price insight for it."""
        quotes, payload = self._search(request)
        return Findings(cheapest_only(quotes), [], parse_insight(payload), flights=quotes)

    def _search(self, request: SearchRequest) -> tuple[list[Quote], list | None]:
        filters = _search_filters(request)
        session = _PayloadKeepingSearch()
        fetch = partial(session.flights, filters, **self._locale())
        blocked = ProviderBlockedError
        flights = _guarded(fetch, parse_failure=blocked, rejection=blocked)
        quotes = [
            _flight_quote(request, flight, flight_link(filters, flight, self._currency))
            for flight in flights
            if flight.price is not None and flight.legs
        ]
        within_stops = [quote for quote in quotes if _within_stops(quote, request.max_stops)]
        return within_stops, session.payload

    def _locale(self) -> dict[str, str]:
        return {"currency": self._currency, "language": LANGUAGE, "country": COUNTRY}


def parse_insight(payload: list | None) -> PriceInsight | None:
    try:
        part = payload[INSIGHT_PART]
        history = tuple(
            (int(millis) // MILLIS_PER_SECOND, float(price)) for millis, price in part[10][0]
        )
        insight = PriceInsight(float(part[1][1]), float(part[4][1]), float(part[5][1]), history)
    except (IndexError, TypeError, ValueError):
        return None
    has_range = 0 < insight.typical_low < insight.typical_high
    return insight if has_range else None


def airline_name(code: str | None) -> str:
    if not code:
        return ""
    if code in AIRLINE_NAME_OVERRIDES:
        return AIRLINE_NAME_OVERRIDES[code]
    member = Airline.__members__.get(_member_name(code))
    return member.value if member else code


def _guarded[Result](
    call: Callable[[], Result],
    *,
    parse_failure: type[ProviderError],
    rejection: type[ProviderError],
) -> Result:
    """Runs a call, raising the caller's error for a refused request or an unreadable page."""
    try:
        return call()
    except SearchRejectedError as error:
        is_gated = error.code == FAILED_PRECONDITION
        refusal = ProviderBlockedError if is_gated else rejection
        raise refusal(str(error)) from error
    except SearchHTTPError as error:
        if error.status_code in BLOCKING_STATUS_CODES:
            raise ProviderBlockedError(str(error)) from error
        raise ProviderError(str(error)) from error
    except SearchParseError as error:
        raise parse_failure(str(error)) from error
    except SearchClientError as error:
        raise ProviderError(str(error)) from error


def _airport(code: str) -> Airport | None:
    return Airport.__members__.get(_member_name(code))


def _member_name(code: str) -> str:
    """The library prefixes codes that start with a digit, which cannot name an enum member."""
    return f"_{code}" if code[0].isdigit() else code


def _airport_tokens(codes: tuple[str, ...]) -> list[list]:
    airports = [_airport(code) for code in codes[:MAX_AIRPORTS_PER_SIDE]]
    tokens = [[airport, 0] for airport in airports if airport is not None]
    if not tokens:
        raise ProviderError(f"no known airports among {codes}")
    return tokens


def _explore_filters(request: ExploreRequest) -> ExploreSearchFilters:
    """One-way only. Explore answers round-trip requests with one-way prices."""
    origin = _airport(request.origin)
    if origin is None:
        raise ProviderError(f"unknown origin {request.origin}")
    return ExploreSearchFilters(
        origin=origin,
        destination=REGIONS[request.region],
        departure_date=request.depart_date,
        trip_type=TripType.ONE_WAY,
        stops=STOP_LIMITS.get(request.max_stops, MaxStops.ANY),
        seat_type=SEATS[request.cabin],
    )


def _is_priced(found: ExploreDestination) -> bool:
    return found.price is not None and bool(found.destination_airport)


def _explore_quote(request: ExploreRequest, found: ExploreDestination) -> Quote:
    return Quote(
        origin=request.origin,
        destination=found.destination_airport,
        depart_date=found.departure_date or request.depart_date,
        return_date="",
        price=float(found.price),
        stops=found.stops,
        carrier=found.airline,
        duration_min=found.duration_minutes,
        via="",
        source=EXPLORE_SOURCE,
        cabin=request.cabin,
    )


def _search_filters(request: SearchRequest) -> FlightSearchFilters:
    origins = _airport_tokens(request.origins)
    destinations = _airport_tokens(request.destinations)
    segments = [_segment(origins, destinations, request.depart_date)]
    if request.return_date:
        segments.append(_segment(destinations, origins, request.return_date))
    return FlightSearchFilters(
        trip_type=TripType.ROUND_TRIP if request.return_date else TripType.ONE_WAY,
        passenger_info=PassengerInfo(adults=1),
        flight_segments=segments,
        stops=STOP_LIMITS.get(request.max_stops, MaxStops.ANY),
        seat_type=SEATS[request.cabin],
        layover_restrictions=_layover_restrictions(request.layover_airports),
    )


def _segment(sources: list[list], targets: list[list], travel_date: str) -> FlightSegment:
    return FlightSegment(
        departure_airport=sources, arrival_airport=targets, travel_date=travel_date
    )


def _layover_restrictions(codes: tuple[str, ...]) -> LayoverRestrictions | None:
    airports = [airport for airport in map(_airport, codes) if airport is not None]
    return LayoverRestrictions(airports=airports) if airports else None


def _flight_quote(request: SearchRequest, flight: FlightResult, link: str) -> Quote:
    first_leg = flight.legs[0]
    last_leg = flight.legs[-1]
    return Quote(
        origin=_code(first_leg.departure_airport),
        destination=_code(last_leg.arrival_airport),
        depart_date=request.depart_date,
        return_date=request.return_date,
        price=float(flight.price),
        stops=flight.stops,
        carrier=_code(first_leg.airline),
        duration_min=flight.duration,
        via=",".join(_layovers(flight.legs)),
        source=SOURCE,
        cabin=request.cabin,
        t_depart=first_leg.departure_datetime.strftime(CLOCK_FORMAT),
        flight_numbers=" ".join(_flight_number(leg) for leg in flight.legs),
        link=link,
    )


def _layovers(legs: list[FlightLeg]) -> list[str]:
    return [
        f"{_code(arriving.arrival_airport)}:{_minutes_between(arriving, departing)}"
        for arriving, departing in pairwise(legs)
    ]


def _minutes_between(arriving: FlightLeg, departing: FlightLeg) -> int:
    waiting = departing.departure_datetime - arriving.arrival_datetime
    return int(waiting.total_seconds() // SECONDS_PER_MINUTE)


def _flight_number(leg: FlightLeg) -> str:
    return f"{_code(leg.airline)}{leg.flight_number}"


def _code(member: Enum) -> str:
    return member.name.removeprefix("_")


def _within_stops(quote: Quote, max_stops: int) -> bool:
    return quote.stops is None or quote.stops <= max_stops
