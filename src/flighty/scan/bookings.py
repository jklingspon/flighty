"""Searches the trips already booked, to tell when a fare falls below the price paid."""

from collections.abc import Iterable
from datetime import date

from flighty.clock import SECONDS_PER_DAY, SECONDS_PER_HOUR, days_later, now, today
from flighty.db import Database
from flighty.db.rows import Booking
from flighty.providers import Quote, SearchRequest, cheapest
from flighty.scan import jobs

BOOKED_TAG = "booked:"
BOOKED_PRIORITY = 7.0
FREE_CANCELLATION_S = SECONDS_PER_DAY
FREE_CANCELLATION_LEAD_DAYS = 7
CHECK_WHILE_CANCELLABLE_S = SECONDS_PER_HOUR
CHECK_LATER_S = 12 * SECONDS_PER_HOUR
MIN_FALL_USD = 25
REALERT_RATIO = 0.95
SELECT_BOOKING = f"SELECT {Booking.columns()} FROM booking"
STORE_CHECK = (
    "UPDATE booking SET price = :price, price_carrier = :price_carrier, link = :link, "
    "own_price = :own_price, checked_at = :checked_at WHERE id = :id"
)


def upcoming(db: Database) -> list[Booking]:
    return db.select(
        Booking,
        f"{SELECT_BOOKING} WHERE depart_date >= ? ORDER BY depart_date, id",
        (today().isoformat(),),
    )


def advance(db: Database, max_stops: int) -> int:
    """Queues a search of every booked trip whose last one is too old."""
    due = [booking for booking in upcoming(db) if _is_due(booking)]
    queued = 0
    for booking in due:
        tag = f"{BOOKED_TAG}{booking.id}"
        if not jobs.is_queued(db, tag):
            jobs.enqueue_search(db, _request(booking, max_stops), BOOKED_PRIORITY, tag)
            queued += 1
    return queued


def record(db: Database, tag: str, flights: Iterable[Quote]) -> Booking | None:
    """Stores the lowest fares found and returns the booking when it has become cheaper."""
    if not is_booked_trip(tag):
        return None
    booking_id = int(tag.removeprefix(BOOKED_TAG))
    booking = _load(db, booking_id)
    if booking is None:
        return None
    flights = list(flights)
    lowest = cheapest(flights)
    own = cheapest([flight for flight in flights if flight.carrier == booking.carrier])
    check = {
        "id": booking_id,
        "price": lowest.price if lowest else None,
        "price_carrier": lowest.carrier if lowest else None,
        "link": lowest.link if lowest else "",
        "own_price": own.price if own else None,
        "checked_at": now(),
    }
    db.execute(STORE_CHECK, check)
    checked = _load(db, booking_id)
    return checked if _is_news(checked) else None


def mark_alerted(db: Database, booking: Booking) -> None:
    price = usable_price(booking)
    db.execute("UPDATE booking SET alerted_price = ? WHERE id = ?", (price, booking.id))


def usable_price(booking: Booking) -> float | None:
    """Any airline's fare while cancelling is free, and later only that of the same airline."""
    if hours_to_cancel(booking) or not booking.carrier:
        return booking.price
    return booking.own_price


def hours_to_cancel(booking: Booking) -> int:
    """Whole hours left of the free cancellation, or 0 when the rule does not apply."""
    booked_on = date.fromtimestamp(booking.booked_at).isoformat()
    if booking.depart_date < days_later(booked_on, FREE_CANCELLATION_LEAD_DAYS):
        return 0
    return max(0, booking.booked_at + FREE_CANCELLATION_S - now()) // SECONDS_PER_HOUR


def is_booked_trip(tag: str) -> bool:
    return tag.startswith(BOOKED_TAG)


def _load(db: Database, booking_id: int) -> Booking | None:
    return db.select_one(Booking, f"{SELECT_BOOKING} WHERE id = ?", (booking_id,))


def _is_due(booking: Booking) -> bool:
    interval_s = CHECK_WHILE_CANCELLABLE_S if hours_to_cancel(booking) else CHECK_LATER_S
    return booking.checked_at <= now() - interval_s


def _is_news(booking: Booking) -> bool:
    price = usable_price(booking)
    if price is None or price > booking.paid - MIN_FALL_USD:
        return False
    return booking.alerted_price is None or price < booking.alerted_price * REALERT_RATIO


def _request(booking: Booking, max_stops: int) -> SearchRequest:
    return SearchRequest(
        origins=(booking.origin,),
        destinations=(booking.destination,),
        depart_date=booking.depart_date,
        return_date=booking.return_date,
        max_stops=max_stops,
        cabin=booking.cabin,
    )
