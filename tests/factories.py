"""Stored rows with plain defaults, so a test names only the fields it is about."""

from typing import Any

from flighty.db.rows import Fare

FARE_DEFAULTS = {
    "origin": "SAN",
    "destination": "NRT",
    "depart_date": "2099-03-01",
    "return_date": "",
    "price": 500.0,
    "stops": 1,
    "carrier": "NH",
    "duration_min": 700,
    "via": "",
    "cabin": "economy",
    "t_depart": "",
    "flight_numbers": "",
    "link": "",
    "source": "google",
    "first_seen": 0,
    "last_seen": 0,
    "expected": None,
    "z": None,
    "state": "live",
}


def stored_fare(**fields: Any) -> Fare:
    return Fare(**(FARE_DEFAULTS | fields))
