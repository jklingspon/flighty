import pytest

from api_client import api_client
from flighty.alerts.alerter import Alerter
from flighty.clock import SECONDS_PER_HOUR, days_from_today, now
from flighty.db.rows import Booking
from flighty.providers import Findings, Quote
from flighty.scan import bookings, jobs
from flighty.scan.scanner import Scanner

DEPART, RETURN = days_from_today(60).isoformat(), days_from_today(70).isoformat()
BODY = {
    "name": "Tokyo in spring",
    "origin": "lax",
    "destination": "NRT",
    "depart_date": DEPART,
    "return_date": RETURN,
    "carrier": "dl",
    "paid": 900.0,
}


class Google:
    def __init__(self):
        self.prices = {}

    def cheapest(self, request):
        route = (request.origins[0], request.destinations[0])
        dates = (request.depart_date, request.return_date)
        flights = [
            Quote(*route, *dates, price, 0, carrier, 700, "", "google")
            for carrier, price in self.prices.items()
        ]
        return Findings(flights[:1], [], flights=flights)


@pytest.fixture
def client(app):
    return api_client(app)


@pytest.fixture
def google(app):
    app.google = Google()
    return app.google


@pytest.fixture
def announced(app, monkeypatch):
    """The title and text of every phone message."""
    sent = []

    def note(_, title: str, body: str, link: str) -> None:
        sent.append((title, body))

    monkeypatch.setattr(Alerter, "_notify_phone", note)
    return sent


def check(app, google, **prices: float) -> None:
    google.prices = prices
    app.db.execute("UPDATE booking SET checked_at = 0")
    bookings.advance(app.db, max_stops=1)
    Scanner(app).google_step()


def end_free_cancellation(app) -> None:
    app.db.execute("UPDATE booking SET booked_at = booked_at - ?", (25 * SECONDS_PER_HOUR,))


def test_a_booking_is_searched_at_once_on_its_own_dates(app, client):
    (added,) = client.post("/api/bookings", json=BODY).json()
    assert (added["origin"], added["airline"], added["price"]) == ("LAX", "Delta Air Lines", None)
    assert added["hours_to_cancel"] in {23, 24}
    job = jobs.next_search_job(app.db)
    assert (job.request.depart_date, job.request.return_date) == (DEPART, RETURN)
    assert bookings.advance(app.db, max_stops=1) == 0


def test_while_cancelling_is_free_any_airline_counts(app, client, google, announced):
    client.post("/api/bookings", json=BODY)
    check(app, google, ZG=700.0, DL=890.0)
    ((title, text),) = announced
    assert title == "Cheaper now LAX to NRT $700, you paid $900"
    assert "cancelled for free for another" in text
    (shown,) = client.get("/api/bookings").json()
    assert (shown["price"], shown["own_price"]) == (700.0, 890.0)


def test_later_only_the_same_airline_counts(app, client, google, announced):
    client.post("/api/bookings", json=BODY)
    end_free_cancellation(app)
    check(app, google, ZG=700.0, DL=890.0)
    assert announced == []
    check(app, google, ZG=700.0, DL=800.0)
    ((title, text),) = announced
    assert "$800, you paid $900" in title
    assert "credit the difference" in text


def test_the_same_fall_is_told_once_and_a_further_one_again(app, client, google, announced):
    client.post("/api/bookings", json=BODY)
    for price in (700.0, 690.0, 600.0):
        check(app, google, DL=price)
    assert [title.split("$")[1] for title, _ in announced] == ["700, you paid ", "600, you paid "]


def test_a_search_without_flights_leaves_no_price_and_says_nothing(app, client, google, announced):
    client.post("/api/bookings", json=BODY)
    check(app, google)
    assert client.get("/api/bookings").json()[0]["price"] is None
    assert announced == []


def test_booked_trips_stay_out_of_the_fares(app, client, google):
    client.post("/api/bookings", json=BODY)
    check(app, google, DL=60.0)
    assert app.db.scalar("SELECT COUNT(*) FROM fare") == 0


def test_a_departure_within_a_week_has_no_free_cancellation(client):
    soon = BODY | {"depart_date": days_from_today(3).isoformat()}
    (added,) = client.post("/api/bookings", json=soon).json()
    assert added["hours_to_cancel"] == 0


def test_bookings_are_searched_hourly_while_cancellable_and_twice_a_day_later(app, client):
    client.post("/api/bookings", json=BODY)
    app.db.execute("DELETE FROM job")
    app.db.execute("UPDATE booking SET checked_at = ?", (now() - 2 * SECONDS_PER_HOUR,))
    end_free_cancellation(app)
    assert bookings.advance(app.db, max_stops=1) == 0
    app.db.execute("UPDATE booking SET booked_at = ?", (now(),))
    assert bookings.advance(app.db, max_stops=1) == 1


def test_a_removed_booking_is_gone_and_its_search_changes_nothing(app, client, google):
    (added,) = client.post("/api/bookings", json=BODY).json()
    assert client.delete(f"/api/bookings/{added['id']}").json() == []
    assert client.delete(f"/api/bookings/{added['id']}").status_code == 404
    Scanner(app).google_step()
    assert app.db.select(Booking, bookings.SELECT_BOOKING) == []


def test_a_booking_that_cannot_be_is_refused(client):
    assert client.post("/api/bookings", json=BODY | {"origin": "QQQ"}).status_code == 400
    backwards = BODY | {"return_date": days_from_today(50).isoformat()}
    refused = client.post("/api/bookings", json=backwards)
    assert refused.status_code == 422
    assert refused.json()["detail"] == "the return is before the departure"
