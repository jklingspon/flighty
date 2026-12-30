"""The JSON bodies the write routes accept. A body that does not fit is answered with 422."""

import re
from datetime import date, time
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    Field,
    StringConstraints,
    model_validator,
)

from flighty.alerts.trip_limits import WEEKDAYS
from flighty.chain.solver import MAX_STOPS
from flighty.db import ColumnValue
from flighty.trip import Trip

DEFAULT_MAX_NIGHTS = 365
DEFAULT_MAX_STOPS = 2
DAY_NAME_CHARS = 3
CLOCK_FORMAT = "%H:%M"


def _blank_as_none(value: Any) -> Any:
    return None if value == "" else value


def _iso_or_blank(day: date | None) -> str:
    return day.isoformat() if day else ""


def _clock_or_blank(clock: time | None) -> str:
    return clock.strftime(CLOCK_FORMAT) if clock else ""


def _weekday_list(text: str) -> str:
    """Day names in any case, such as "Fri, saturday", as the short names stored with a rule."""
    named = [word[:DAY_NAME_CHARS].lower() for word in re.findall(r"\w+", text)]
    unknown = [day for day in named if day not in WEEKDAYS]
    if unknown:
        raise ValueError(f"not a weekday: {', '.join(unknown)}")
    return ", ".join(day for day in WEEKDAYS if day in named)


def _airline_list(text: str) -> str:
    return ", ".join(re.findall(r"\w+", text.upper()))


Filled = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
AirportCode = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1)]
AirlineCode = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True)]
OptionalDate = Annotated[date | None, BeforeValidator(_blank_as_none)]
OptionalClock = Annotated[time | None, BeforeValidator(_blank_as_none)]
Weekdays = Annotated[str, AfterValidator(_weekday_list)]
AirlineCodes = Annotated[str, AfterValidator(_airline_list)]
Count = Annotated[int, Field(ge=0)]
OptionalCount = Annotated[Count | None, BeforeValidator(_blank_as_none)]
OptionalPrice = Annotated[float | None, BeforeValidator(_blank_as_none)]


class FareFilter(BaseModel):
    """What the search view asks for, where a blank field sets no limit."""

    origins: str = ""
    destinations: str = ""
    trip: Literal["any", "rt", "ow"] = "rt"
    depart_from: OptionalDate = None
    depart_to: OptionalDate = None
    min_nights: OptionalCount = None
    max_nights: OptionalCount = None
    max_price: OptionalPrice = None
    max_stops: OptionalCount = None
    max_hours: OptionalCount = None
    weekdays: Weekdays = ""
    per: Literal["date", "destination", "flight"] = "date"


class RouteSweep(BaseModel):
    origin: AirportCode
    destination: AirportCode


class FareCheck(BaseModel):
    origin: AirportCode
    destination: AirportCode
    depart_date: date
    return_date: OptionalDate = None

    def trip(self) -> Trip:
        depart_date = self.depart_date.isoformat()
        return Trip(self.origin, self.destination, depart_date, _iso_or_blank(self.return_date))


class BookingFields(BaseModel):
    """A trip the user has bought. A blank airline means that any airline is compared."""

    name: Filled
    origin: AirportCode
    destination: AirportCode
    depart_date: date
    return_date: OptionalDate = None
    cabin: Literal["economy", "premium_economy", "business", "first"] = "economy"
    carrier: AirlineCode = ""
    paid: float = Field(gt=0)

    @model_validator(mode="after")
    def _returns_after_leaving(self) -> Self:
        if self.return_date and self.return_date < self.depart_date:
            raise ValueError("the return is before the departure")
        return self

    def columns(self) -> dict[str, ColumnValue]:
        dates = {
            "depart_date": self.depart_date.isoformat(),
            "return_date": _iso_or_blank(self.return_date),
        }
        return self.model_dump() | dates


class SpecToResolve(BaseModel):
    spec: str = ""


class GroupFields(BaseModel):
    name: Filled
    role: Literal["origin", "destination"]
    spec: Filled
    weight: float = Field(1.0, gt=0)
    enabled: bool = True

    def columns(self) -> dict[str, ColumnValue]:
        return self.model_dump()


class RuleFields(BaseModel):
    """A watch rule as the interface sends it, where a blank date or count means no limit."""

    name: Filled
    origins: Filled
    destinations: Filled
    trip: Literal["any", "rt", "ow"] = "any"
    depart_from: OptionalDate = None
    depart_to: OptionalDate = None
    min_nights: OptionalCount = None
    max_nights: OptionalCount = None
    max_price: float = Field(gt=0)
    max_stops: Count = DEFAULT_MAX_STOPS
    enabled: bool = True
    return_by: OptionalDate = None
    weekdays: Weekdays = ""
    leave_after: OptionalClock = None
    leave_before: OptionalClock = None
    max_hours: OptionalCount = None
    avoid_airlines: AirlineCodes = ""
    with_bag: bool = False

    def columns(self) -> dict[str, ColumnValue]:
        limits = {
            "depart_from": _iso_or_blank(self.depart_from),
            "depart_to": _iso_or_blank(self.depart_to),
            "min_nights": self.min_nights or 0,
            "max_nights": self.max_nights or DEFAULT_MAX_NIGHTS,
            "return_by": _iso_or_blank(self.return_by),
            "leave_after": _clock_or_blank(self.leave_after),
            "leave_before": _clock_or_blank(self.leave_before),
            "max_hours": self.max_hours or 0,
        }
        return self.model_dump() | limits


class ChainStop(BaseModel):
    spec: Filled
    min_nights: Count
    max_nights: Count

    @model_validator(mode="after")
    def _longest_stay_covers_the_shortest(self) -> Self:
        if self.max_nights < self.min_nights:
            raise ValueError(f"the longest stay in {self.spec} is shorter than the shortest")
        return self


class ChainPlan(BaseModel):
    home: Filled
    stops: list[ChainStop] = Field(min_length=1, max_length=MAX_STOPS)
    start: date
    end: date

    @model_validator(mode="after")
    def _window_ends_after_it_starts(self) -> Self:
        if self.end < self.start:
            raise ValueError("the window ends before it starts")
        return self
