"""The current time and the date arithmetic the modules share."""

import time
from datetime import UTC, date, datetime, timedelta

SECONDS_PER_MINUTE = 60
SECONDS_PER_HOUR = 3600
SECONDS_PER_DAY = 86400


def now() -> int:
    return int(time.time())


def today() -> date:
    return date.today()


def today_in_utc() -> date:
    return datetime.now(UTC).date()


def days_from_today(days: int) -> date:
    return today() + timedelta(days=days)


def start_of_local_day() -> int:
    local = time.localtime()
    midnight = time.mktime((local.tm_year, local.tm_mon, local.tm_mday, 0, 0, 0, 0, 0, -1))
    return int(midnight)


def nights_between(depart_date: str, return_date: str) -> int:
    return (date.fromisoformat(return_date) - date.fromisoformat(depart_date)).days


def days_later(day: str, days: int) -> str:
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def date_pair(depart: date, nights: int | None) -> tuple[str, str]:
    """Departure and return as stored, with an empty return for a one-way."""
    if nights is None:
        return depart.isoformat(), ""
    return depart.isoformat(), (depart + timedelta(days=nights)).isoformat()
