"""Price history of individual flights, identified by their flight numbers and dates."""

from dataclasses import dataclass
from operator import attrgetter

from flighty.clock import SECONDS_PER_DAY, now, today
from flighty.db import Database, named
from flighty.db.rows import Flight
from flighty.providers import LIVE_SOURCE, Quote

FLIGHTS_KEPT_PER_SEARCH = 12
SEEN_WITHIN_S = 2 * SECONDS_PER_DAY
UPSERT_FLIGHT = (
    "INSERT INTO flight(origin, destination, depart_date, return_date, flight_numbers, cabin, "
    "t_depart, link, carrier, stops, duration_min, via, first_price, first_seen, last_price, "
    "last_seen, low_price, source) "
    "VALUES (:origin, :destination, :depart_date, :return_date, :flight_numbers, :cabin, "
    ":t_depart, :link, :carrier, :stops, :duration_min, :via, :price, :seen_at, :price, "
    ":seen_at, :price, :source) "
    "ON CONFLICT(origin, destination, depart_date, return_date, flight_numbers, cabin) "
    "DO UPDATE SET last_price = excluded.last_price, last_seen = excluded.last_seen, "
    "first_price = IIF(source = excluded.source, first_price, excluded.first_price), "
    "first_seen = IIF(source = excluded.source, first_seen, excluded.first_seen), "
    "low_price = IIF(source = excluded.source, MIN(low_price, excluded.last_price), "
    "excluded.last_price), link = excluded.link, source = excluded.source "
    f"WHERE excluded.source = '{LIVE_SOURCE}' OR source != '{LIVE_SOURCE}'"
)
ADD_POINT_ON_PRICE_CHANGE = (
    "INSERT INTO flight_price(flight_id, seen_at, price) "
    "SELECT flight.id, :seen_at, :price FROM flight "
    "WHERE origin = :origin AND destination = :destination AND depart_date = :depart_date "
    "AND return_date = :return_date AND flight_numbers = :flight_numbers AND cabin = :cabin "
    f"AND :source = '{LIVE_SOURCE}' "
    "AND :price IS NOT (SELECT price FROM flight_price WHERE flight_id = flight.id "
    "ORDER BY seen_at DESC, rowid DESC LIMIT 1)"
)


ROUTE_FLIGHTS = (
    f"SELECT {Flight.columns()}, "
    "(SELECT COUNT(*) FROM flight_price WHERE flight_id = flight.id) - 1 AS price_changes "
    "FROM flight WHERE origin = :origin AND destination = :destination "
    f"AND source = '{LIVE_SOURCE}' AND depart_date >= :today AND last_seen > :seen_since "
    "ORDER BY last_price LIMIT :limit"
)


@dataclass(frozen=True)
class TrackedFlight(Flight):
    price_changes: int


def record(
    db: Database, flights: list[Quote], seen_at: int, most: int | None = FLIGHTS_KEPT_PER_SEARCH
) -> None:
    """Logs the cheapest numbered flights of one search, with a new price point on each change.

    Only prices from Google make a history. Another source adds flights that Google has not shown.
    """
    numbered = [flight for flight in flights if flight.flight_numbers]
    cheapest_first = sorted(numbered, key=attrgetter("price"))
    kept = cheapest_first[:most]
    sightings = [named(flight) | {"seen_at": seen_at} for flight in kept]
    with db.transaction():
        db.executemany(UPSERT_FLIGHT, sightings)
        db.executemany(ADD_POINT_ON_PRICE_CHANGE, sightings)


def route_flights(db: Database, origin: str, destination: str, limit: int) -> list[TrackedFlight]:
    """Recently seen flights of a route that have not departed, cheapest first."""
    recent_and_ahead = {
        "origin": origin,
        "destination": destination,
        "today": today().isoformat(),
        "seen_since": now() - SEEN_WITHIN_S,
        "limit": limit,
    }
    return db.select(TrackedFlight, ROUTE_FLIGHTS, recent_and_ahead)


def price_points(db: Database, flight_id: int) -> list[tuple[int, float]]:
    rows = db.query(
        "SELECT seen_at, price FROM flight_price WHERE flight_id = ? ORDER BY seen_at",
        (flight_id,),
    )
    return [(row["seen_at"], row["price"]) for row in rows]


def forget_departed(db: Database) -> None:
    current_day = today().isoformat()
    with db.transaction():
        db.execute(
            "DELETE FROM flight_price WHERE flight_id IN "
            "(SELECT id FROM flight WHERE depart_date < ?)",
            (current_day,),
        )
        db.execute("DELETE FROM flight WHERE depart_date < ?", (current_day,))
