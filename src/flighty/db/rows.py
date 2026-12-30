"""The stored rows that the modules pass to each other, one frozen dataclass per table."""

from dataclasses import dataclass
from typing import ClassVar

from flighty.db import TableRow
from flighty.trip import Trip


@dataclass(frozen=True)
class Fare(TableRow):
    TABLE: ClassVar[str] = "fare"

    origin: str
    destination: str
    depart_date: str
    return_date: str
    price: float
    stops: int | None
    carrier: str | None
    duration_min: int | None
    via: str
    cabin: str
    t_depart: str
    flight_numbers: str
    link: str
    source: str
    first_seen: int
    last_seen: int
    expected: float | None
    z: float | None
    state: str

    @property
    def trip(self) -> Trip:
        return Trip(self.origin, self.destination, self.depart_date, self.return_date, self.cabin)

    @property
    def route(self) -> tuple[str, str, str]:
        return (self.origin, self.destination, self.trip.kind)


@dataclass(frozen=True)
class Deal(TableRow):
    TABLE: ClassVar[str] = "deal"

    id: int
    origin: str
    destination: str
    kind: str
    depart_date: str
    return_date: str
    price: float
    expected: float
    z: float
    tier: str
    state: str
    carrier: str | None
    stops: int | None
    via: str
    cabin: str
    source: str
    created_at: int
    verified_at: int | None
    next_verify_at: int
    verify_interval_s: int
    misses: int
    expired_at: int | None
    expiry_reason: str
    expired_price: float | None
    alerted_at: int | None
    alerted_price: float | None
    discord_message_id: str | None
    pushed_price: float | None
    duration_min: int | None
    t_depart: str
    flight_numbers: str
    link: str
    opened_tier: str
    opened_source: str

    @property
    def trip(self) -> Trip:
        return Trip(self.origin, self.destination, self.depart_date, self.return_date, self.cabin)


@dataclass(frozen=True)
class Skiplag(TableRow):
    TABLE: ClassVar[str] = "skiplag"

    id: int
    origin: str
    hidden_destination: str
    ticketed_destination: str
    depart_date: str
    price: float
    direct_price: float
    carrier: str | None
    via: str
    first_seen: int
    last_seen: int


@dataclass(frozen=True)
class Booking(TableRow):
    """A trip already paid for, with the lowest fare for it now, overall and on its own airline."""

    TABLE: ClassVar[str] = "booking"

    id: int
    name: str
    origin: str
    destination: str
    depart_date: str
    return_date: str
    cabin: str
    carrier: str
    paid: float
    booked_at: int
    price: float | None
    price_carrier: str | None
    link: str
    own_price: float | None
    checked_at: int
    alerted_price: float | None

    @property
    def trip(self) -> Trip:
        return Trip(self.origin, self.destination, self.depart_date, self.return_date, self.cabin)


@dataclass(frozen=True)
class GatewayFare(TableRow):
    """A round trip from a gateway as swept, with the live prices of it and of its leg."""

    TABLE: ClassVar[str] = "gateway_fare"

    id: int
    gateway: str
    destination: str
    depart_date: str
    return_date: str
    swept_price: float
    seen_at: int
    price: float | None
    carrier: str | None
    link: str
    leg_price: float | None
    leg_origin: str
    leg_carrier: str | None
    leg_link: str
    searched_at: int

    @property
    def trip(self) -> Trip:
        return Trip(self.gateway, self.destination, self.depart_date, self.return_date)


@dataclass(frozen=True)
class Flight(TableRow):
    TABLE: ClassVar[str] = "flight"

    id: int
    origin: str
    destination: str
    depart_date: str
    return_date: str
    flight_numbers: str
    cabin: str
    t_depart: str
    link: str
    carrier: str | None
    stops: int | None
    duration_min: int | None
    via: str
    first_price: float
    first_seen: int
    last_price: float
    last_seen: int
    low_price: float
    source: str

    @property
    def trip(self) -> Trip:
        return Trip(self.origin, self.destination, self.depart_date, self.return_date, self.cabin)


@dataclass(frozen=True)
class WayBack(TableRow):
    TABLE: ClassVar[str] = "way_back"

    away: str
    back_date: str
    price: float | None
    home: str
    carrier: str | None
    t_depart: str
    flight_numbers: str
    link: str
    searched_at: int

    @property
    def trip(self) -> Trip:
        return Trip(self.away, self.home, self.back_date)


@dataclass(frozen=True)
class StoredRule(TableRow):
    """A watch rule as the user wrote it, with its places still unresolved."""

    TABLE: ClassVar[str] = "watch_rule"

    id: int
    name: str
    origins: str
    destinations: str
    trip: str
    depart_from: str
    depart_to: str
    min_nights: int
    max_nights: int
    max_price: float
    max_stops: int
    enabled: int
    return_by: str
    weekdays: str
    leave_after: str
    leave_before: str
    max_hours: int
    avoid_airlines: str
    with_bag: int


@dataclass(frozen=True)
class RuleMatch(TableRow):
    TABLE: ClassVar[str] = "rule_match"

    id: int
    rule_id: int
    origin: str
    destination: str
    depart_date: str
    return_date: str
    price: float
    stops: int | None
    carrier: str | None
    duration_min: int | None
    via: str
    cabin: str
    t_depart: str
    flight_numbers: str
    link: str
    found_at: int
    alerted_price: float | None

    @property
    def trip(self) -> Trip:
        return Trip(self.origin, self.destination, self.depart_date, self.return_date, self.cabin)


@dataclass(frozen=True)
class HuntCell(TableRow):
    TABLE: ClassVar[str] = "hunt_cell"

    rule_id: int
    depart_date: str
    return_date: str
    price: float | None
    origin: str
    destination: str
    t_depart: str
    flight_numbers: str
    searched_at: int

    @property
    def trip(self) -> Trip:
        return Trip(self.origin, self.destination, self.depart_date, self.return_date)


@dataclass(frozen=True)
class SplitPart(TableRow):
    TABLE: ClassVar[str] = "split_part"

    rule_id: int
    depart_date: str
    return_date: str
    plan: str
    part: str
    price: float | None
    origin: str
    destination: str
    part_depart: str
    part_return: str
    t_depart: str
    flight_numbers: str
    searched_at: int


@dataclass(frozen=True)
class SentinelHit(TableRow):
    TABLE: ClassVar[str] = "sentinel_hit"

    id: int
    at: int
    origin: str
    destination: str
    cabin: str
    depart_date: str
    price: float
    usual: float
    reason: str
    confirmed_one_way: float | None
    confirmed_round_trip: float | None
    return_date: str
    checked_at: int | None

    @property
    def trip(self) -> Trip:
        return Trip(self.origin, self.destination, self.depart_date, self.return_date, self.cabin)

    @property
    def live_price(self) -> float | None:
        """What the live search found for the trip that collapsed."""
        return self.confirmed_round_trip if self.return_date else self.confirmed_one_way


@dataclass(frozen=True)
class StoredTip(TableRow):
    TABLE: ClassVar[str] = "tip"

    id: int
    source: str
    title: str
    link: str
    published_at: int
    price: float | None
    matched: str
    destinations: str
    mistake: int
    first_seen: int


@dataclass(frozen=True)
class RecallCause(TableRow):
    """Why a published deal was found late or missed, as judged from the probe log."""

    TABLE: ClassVar[str] = "recall_cause"

    tip_id: int
    trip: str
    cover: str
    cover_age_s: int | None
    seen_price: float | None
    seen_z: float | None
    cause: str
    judged_at: int


@dataclass(frozen=True)
class LoggedProbe(TableRow):
    TABLE: ClassVar[str] = "probe_log"

    id: int
    at: int
    provider: str
    kind: str
    purpose: str
    label: str
    ok: int
    quotes: int
    elapsed_ms: int
    error: str


@dataclass(frozen=True)
class ArmRecord(TableRow):
    TABLE: ClassVar[str] = "scan_arm"

    id: str
    alpha: float
    beta: float
    runs: int
    hits: int
    last_run: int


@dataclass(frozen=True)
class ModelRun(TableRow):
    TABLE: ClassVar[str] = "model_run"

    id: int
    trained_at: int
    rows: int
    mae_model: float
    mae_baseline: float
    path: str


@dataclass(frozen=True)
class VerdictRate(TableRow):
    """How many backtested drop signals of one verdict a model gave, and how many came true."""

    TABLE: ClassVar[str] = "drop_calibration"

    run_id: int
    verdict: str
    signals: int
    drops: int

    @property
    def rate(self) -> float:
        return self.drops / self.signals


@dataclass(frozen=True)
class FittedPrior(TableRow):
    TABLE: ClassVar[str] = "distance_prior"

    kind: str
    intercept: float
    slope: float
    sigma: float
    n: int
    updated_at: int


@dataclass(frozen=True)
class MonthOffset(TableRow):
    """How a month moves the log price of an airport or a two-letter country.

    The shift is the bounded value that scoring uses, and measured is the plain median behind it.
    """

    TABLE: ClassVar[str] = "month_offset"

    place: str
    kind: str
    month: str
    shift: float
    measured: float
    trips: int


@dataclass(frozen=True)
class RouteStat(TableRow):
    TABLE: ClassVar[str] = "route_stat"

    origin: str
    destination: str
    kind: str
    n: int
    median_log: float
    bag_median_log: float | None
    mad_log: float
    min_price: float
    updated_at: int


@dataclass(frozen=True)
class RouteInsight(TableRow):
    TABLE: ClassVar[str] = "route_insight"

    origin: str
    destination: str
    kind: str
    typical_low: float
    typical_high: float
    samples: int
    updated_at: int


@dataclass(frozen=True)
class StoredGroup(TableRow):
    """A watch group as the user wrote it, with its spec still unresolved."""

    TABLE: ClassVar[str] = "watch_group"

    id: int
    name: str
    role: str
    spec: str
    weight: float
    enabled: int
