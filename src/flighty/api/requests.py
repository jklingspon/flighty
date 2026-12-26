"""The JSON bodies the write routes accept. A body that does not fit is answered with 422."""

from datetime import date
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, BeforeValidator, Field, StringConstraints, model_validator

from flighty.chain.solver import MAX_STOPS
from flighty.db import ColumnValue
from flighty.trip import Trip

DEFAULT_MAX_NIGHTS = 365
DEFAULT_MAX_STOPS = 2


def _blank_as_none(value: Any) -> Any:
    return None if value == "" else value


def _iso_or_blank(day: date | None) -> str:
    return day.isoformat() if day else ""


Filled = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
AirportCode = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1)]
AirlineCode = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True)]
OptionalDate = Annotated[date | None, BeforeValidator(_blank_as_none)]
Count = Annotated[int, Field(ge=0)]
OptionalCount = Annotated[Count | None, BeforeValidator(_blank_as_none)]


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

    def columns(self) -> dict[str, ColumnValue]:
        limits = {
            "depart_from": _iso_or_blank(self.depart_from),
            "depart_to": _iso_or_blank(self.depart_to),
            "min_nights": self.min_nights or 0,
            "max_nights": self.max_nights or DEFAULT_MAX_NIGHTS,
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
