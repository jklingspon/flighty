"""The periods the user can travel in, written as '2027-03-10 to 2027-03-25, 2027-06-01 to ...'."""

from dataclasses import dataclass
from datetime import date

from flighty.trip import Trip

BETWEEN_DATES = " to "


@dataclass(frozen=True)
class TravelWindow:
    first_day: str
    last_day: str

    def holds(self, trip: Trip) -> bool:
        """True when the whole trip lies in the window. A one-way only has to leave in it."""
        last_flight = trip.return_date or trip.depart_date
        return self.first_day <= trip.depart_date and last_flight <= self.last_day


def parse_windows(text: str) -> list[TravelWindow]:
    """Raises a ValueError for a period that is no pair of dates in order."""
    return [_parse_window(period) for period in text.split(",") if period.strip()]


def is_travel_time(trip: Trip, windows: list[TravelWindow]) -> bool:
    """Every trip fits while no window is set."""
    return not windows or any(window.holds(trip) for window in windows)


def _parse_window(period: str) -> TravelWindow:
    first_day, last_day = (
        date.fromisoformat(day.strip()).isoformat() for day in period.split(BETWEEN_DATES)
    )
    if last_day < first_day:
        raise ValueError(f"{period.strip()} ends before it starts")
    return TravelWindow(first_day, last_day)
