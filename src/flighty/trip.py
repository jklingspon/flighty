"""A trip is a route with its dates, one way when it has no return date."""

from dataclasses import dataclass

from flighty.clock import nights_between

ONE_WAY = "ow"
ROUND_TRIP = "rt"
KINDS = (ONE_WAY, ROUND_TRIP)
KIND_SQL = "CASE WHEN return_date = '' THEN 'ow' ELSE 'rt' END"
ECONOMY = "economy"


@dataclass(frozen=True)
class Trip:
    origin: str
    destination: str
    depart_date: str
    return_date: str = ""
    cabin: str = ECONOMY

    @property
    def kind(self) -> str:
        return kind_of(self.return_date)

    @property
    def nights(self) -> int | None:
        if not self.return_date:
            return None
        return nights_between(self.depart_date, self.return_date)

    @property
    def outbound(self) -> "Trip":
        """The same departure as a one-way."""
        return Trip(self.origin, self.destination, self.depart_date, "", self.cabin)


def kind_of(return_date: str) -> str:
    return ROUND_TRIP if return_date else ONE_WAY
