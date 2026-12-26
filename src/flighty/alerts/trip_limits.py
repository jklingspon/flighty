"""The optional limits of a watch rule: dates, hours, length, airlines and bags."""

from dataclasses import dataclass
from datetime import date

from flighty.bags import price_with_bag
from flighty.db.rows import StoredRule
from flighty.providers import Quote

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
START_OF_DAY = "00:00"
END_OF_DAY = "23:59"
MINUTES_PER_HOUR = 60


@dataclass(frozen=True)
class TripLimits:
    """An empty field sets no limit. A detail the source left out is accepted."""

    return_by: str = ""
    weekdays: frozenset[int] = frozenset()
    leave_after: str = START_OF_DAY
    leave_before: str = END_OF_DAY
    max_hours: int = 0
    avoid_airlines: frozenset[str] = frozenset()
    with_bag: bool = False

    def allow_dates(self, depart_date: str, return_date: str) -> bool:
        is_back_late = bool(self.return_by) and return_date > self.return_by
        weekday = date.fromisoformat(depart_date).weekday()
        return not is_back_late and (not self.weekdays or weekday in self.weekdays)

    def allow_flight(self, quote: Quote) -> bool:
        return (
            self._allow_departure(quote.t_depart)
            and self._allow_length(quote.duration_min)
            and quote.carrier not in self.avoid_airlines
        )

    def price_of(self, quote: Quote) -> float:
        return price_with_bag(quote) if self.with_bag else quote.price

    def _allow_departure(self, t_depart: str) -> bool:
        return not t_depart or self.leave_after <= t_depart <= self.leave_before

    def _allow_length(self, duration_min: int | None) -> bool:
        is_unlimited = not self.max_hours or duration_min is None
        return is_unlimited or duration_min <= self.max_hours * MINUTES_PER_HOUR


NO_LIMITS = TripLimits()


def limits_of(stored: StoredRule) -> TripLimits:
    return TripLimits(
        return_by=stored.return_by,
        weekdays=frozenset(WEEKDAYS.index(day) for day in _words(stored.weekdays)),
        leave_after=stored.leave_after or START_OF_DAY,
        leave_before=stored.leave_before or END_OF_DAY,
        max_hours=stored.max_hours,
        avoid_airlines=frozenset(_words(stored.avoid_airlines)),
        with_bag=bool(stored.with_bag),
    )


def _words(listed: str) -> list[str]:
    return [word.strip() for word in listed.split(",") if word.strip()]
