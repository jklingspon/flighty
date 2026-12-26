"""Routes that list, add and remove the trips already booked."""

from fastapi import HTTPException

from flighty.api import requests, schemas
from flighty.api.context import ModelRouter, RunningApp
from flighty.app import App
from flighty.clock import now
from flighty.db import insert_into
from flighty.db.rows import Booking
from flighty.links import booking_link
from flighty.providers.google import airline_name
from flighty.scan import bookings

INSERT_BOOKING = insert_into(
    "booking",
    (
        "name",
        "origin",
        "destination",
        "depart_date",
        "return_date",
        "cabin",
        "carrier",
        "paid",
        "booked_at",
    ),
)
UNKNOWN_AIRPORT = 400
NOT_FOUND = 404
router = ModelRouter()


@router.get("/api/bookings")
def booked_trips(app: RunningApp) -> list[schemas.Booking]:
    return _shown(app)


@router.post("/api/bookings")
def add_booking(app: RunningApp, body: requests.BookingFields) -> list[schemas.Booking]:
    if body.origin not in app.index or body.destination not in app.index:
        raise HTTPException(UNKNOWN_AIRPORT, "unknown airport")
    app.db.execute(INSERT_BOOKING, body.columns() | {"booked_at": now()})
    bookings.advance(app.db, app.settings.get("trip.max_stops"))
    return _shown(app)


@router.delete("/api/bookings/{booking_id}")
def remove_booking(app: RunningApp, booking_id: int) -> list[schemas.Booking]:
    deleted = app.db.execute("DELETE FROM booking WHERE id = ?", (booking_id,))
    if deleted.rowcount == 0:
        raise HTTPException(NOT_FOUND, f"no booking has the id {booking_id}")
    return _shown(app)


def _shown(app: App) -> list[schemas.Booking]:
    return [_booking(app, booking) for booking in bookings.upcoming(app.db)]


def _booking(app: App, booking: Booking) -> schemas.Booking:
    return schemas.Booking(
        id=booking.id,
        name=booking.name,
        origin=booking.origin,
        destination=booking.destination,
        depart_date=booking.depart_date,
        return_date=booking.return_date,
        cabin=booking.cabin,
        airline=airline_name(booking.carrier) if booking.carrier else "",
        paid=booking.paid,
        price=booking.price,
        price_airline=airline_name(booking.price_carrier) if booking.price_carrier else "",
        own_price=booking.own_price,
        hours_to_cancel=bookings.hours_to_cancel(booking),
        checked_at=booking.checked_at,
        link=booking_link(booking.link, booking.trip, app.currency),
    )
