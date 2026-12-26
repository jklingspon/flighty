"""Prices a way home for the best hidden-city fares and compares the pair with a round trip.

A hidden-city ticket must be a one-way, so the return is a separate ordinary one-way ticket.
"""

from dataclasses import dataclass

from flighty.clock import SECONDS_PER_DAY, days_later, now, today
from flighty.db import Database
from flighty.db.rows import Skiplag
from flighty.providers import Quote, SearchRequest, cheapest
from flighty.scan import jobs
from flighty.scan.jobs import FinishedSearch

HIDDEN_TAG = "hidden:"
HIDDEN_PRIORITY = 3.5
STAYS_NIGHTS = (4, 7)
CANDIDATES_PER_ROUND = 6
MIN_ONE_WAY_SAVING_USD = 30
REPRICE_AFTER_S = SECONDS_PER_DAY
MIN_SAVING_RATIO = 0.15
MIN_SAVING_USD = 40
BACK = "back"
ROUND_TRIP = "round_trip"
WORTHWHILE_TRIPS = (
    f"SELECT {Skiplag.columns('skiplag')}, hidden_trip.nights, back_price, back_origin, "
    "back_destination, back_carrier, back_t_depart, back_flight_numbers, round_trip_price, "
    "price + back_price AS total, "
    "round_trip_price - price - back_price AS saving "
    "FROM hidden_trip JOIN skiplag ON skiplag.id = hidden_trip.skiplag_id "
    "WHERE back_price IS NOT NULL AND round_trip_price IS NOT NULL AND depart_date >= ? "
    "AND round_trip_price - price - back_price >= MAX(?, round_trip_price * ?) "
    "ORDER BY saving DESC"
)
CANDIDATES = (
    f"SELECT {Skiplag.columns()} FROM (SELECT *, ROW_NUMBER() OVER "
    "(PARTITION BY hidden_destination, depart_date ORDER BY price) AS price_rank FROM skiplag "
    "WHERE depart_date >= ? AND direct_price - price >= ?) AS fare "
    "WHERE price_rank = 1 AND NOT EXISTS (SELECT 1 FROM hidden_trip "
    "JOIN skiplag AS priced ON priced.id = hidden_trip.skiplag_id "
    "WHERE priced.hidden_destination = fare.hidden_destination "
    "AND priced.depart_date = fare.depart_date AND hidden_trip.searched_at > ?) "
    "ORDER BY direct_price - price DESC LIMIT ?"
)
STORE_WAY_BACK = (
    "UPDATE hidden_trip SET back_price = :price, back_origin = :origin, "
    "back_destination = :destination, back_carrier = :carrier, back_t_depart = :t_depart, "
    "back_flight_numbers = :flight_numbers "
    "WHERE skiplag_id = :skiplag_id AND nights = :nights"
)


@dataclass(frozen=True)
class HiddenCityTrip(Skiplag):
    """A hidden-city fare out with a one-way back, beside the round trip it replaces."""

    nights: int
    back_price: float
    back_origin: str
    back_destination: str
    back_carrier: str | None
    back_t_depart: str
    back_flight_numbers: str
    round_trip_price: float
    total: float
    saving: float

    @property
    def return_date(self) -> str:
        return days_later(self.depart_date, self.nights)


def advance(db: Database, home_airports: tuple[str, ...], max_stops: int) -> int:
    """Queues a return leg and a round trip for the hidden-city fares that save the most."""
    queued = 0
    for fare in _candidates(db):
        for nights in STAYS_NIGHTS:
            queued += _enqueue_pair(db, fare, nights, home_airports, max_stops)
    return queued


def record(db: Database, search: FinishedSearch) -> None:
    """Stores the cheapest way back or round trip found for a hidden-city fare."""
    if not search.tag.startswith(HIDDEN_TAG):
        return
    skiplag_id, nights, part = search.tag.removeprefix(HIDDEN_TAG).split("|")
    trip = (int(skiplag_id), int(nights))
    best = cheapest(search.quotes)
    with db.transaction():
        db.execute(
            "INSERT INTO hidden_trip(skiplag_id, nights, searched_at) VALUES (?, ?, ?) "
            "ON CONFLICT(skiplag_id, nights) DO UPDATE SET searched_at = excluded.searched_at",
            (*trip, now()),
        )
        if best and part == BACK:
            _store_way_back(db, trip, best)
        if best and part == ROUND_TRIP:
            _store_round_trip(db, trip, best)


def is_return_leg(tag: str) -> bool:
    """Return legs start abroad, so they stay out of the fare table of tracked origins."""
    return tag.startswith(HIDDEN_TAG) and tag.endswith(BACK)


def worthwhile_trips(db: Database) -> list[HiddenCityTrip]:
    """Hidden-city out plus one-way back, where the pair clearly beats the round trip."""
    return db.select(
        HiddenCityTrip, WORTHWHILE_TRIPS, (today().isoformat(), MIN_SAVING_USD, MIN_SAVING_RATIO)
    )


def forget_stale(db: Database) -> None:
    """Drops trips whose hidden-city fare is gone."""
    db.execute("DELETE FROM hidden_trip WHERE skiplag_id NOT IN (SELECT id FROM skiplag)")


def _store_way_back(db: Database, trip: tuple[int, int], quote: Quote) -> None:
    skiplag_id, nights = trip
    way_back = {
        "skiplag_id": skiplag_id,
        "nights": nights,
        "price": quote.price,
        "origin": quote.origin,
        "destination": quote.destination,
        "carrier": quote.carrier,
        "t_depart": quote.t_depart,
        "flight_numbers": quote.flight_numbers,
    }
    db.execute(STORE_WAY_BACK, way_back)


def _store_round_trip(db: Database, trip: tuple[int, int], quote: Quote) -> None:
    db.execute(
        "UPDATE hidden_trip SET round_trip_price = ? WHERE skiplag_id = ? AND nights = ?",
        (quote.price, *trip),
    )


def _candidates(db: Database) -> list[Skiplag]:
    """The cheapest fare per place and day, since one trip is sold under many ticketed ends."""
    return db.select(
        Skiplag,
        CANDIDATES,
        (
            today().isoformat(),
            MIN_ONE_WAY_SAVING_USD,
            now() - REPRICE_AFTER_S,
            CANDIDATES_PER_ROUND,
        ),
    )


def _enqueue_pair(
    db: Database, fare: Skiplag, nights: int, home_airports: tuple[str, ...], max_stops: int
) -> int:
    back_date = days_later(fare.depart_date, nights)
    away = (fare.hidden_destination,)
    requests = {
        BACK: SearchRequest(away, home_airports, back_date, "", max_stops),
        ROUND_TRIP: SearchRequest((fare.origin,), away, fare.depart_date, back_date, max_stops),
    }
    queued = 0
    for part, request in requests.items():
        tag = f"{HIDDEN_TAG}{fare.id}|{nights}|{part}"
        if not jobs.is_queued(db, tag):
            jobs.enqueue_search(db, request, HIDDEN_PRIORITY, tag)
            queued += 1
    return queued
