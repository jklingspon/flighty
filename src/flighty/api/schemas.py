"""The JSON every route answers with. web/src/lib/types.ts declares the same shapes."""

from pydantic import BaseModel

from flighty.analysis.audit import MatchRate
from flighty.analysis.deal_outcomes import DealOutcomes
from flighty.analysis.recall import RecallRow
from flighty.analysis.trip_length import LengthOption
from flighty.db.rows import ArmRecord, FittedPrior, LoggedProbe, ModelRun
from flighty.learn.booking_window import BookingCurve, DropSignal
from flighty.scan.jobs import Progress
from flighty.scan.scanner import LaneHealth
from flighty.scan.split import SplitPlan


class FlightDetails(BaseModel):
    stops: int | None
    duration_min: int | None
    via: str
    t_depart: str
    flight_numbers: str


class Ticket(BaseModel):
    airline: str
    nights: int | None
    link: str
    bag_fee: int
    zone: str


class DestinationPlace(BaseModel):
    """Where a destination is. An airport missing from the reference data has no fields."""

    city: str | None = None
    country: str | None = None
    continent: str | None = None
    lat: float | None = None
    lon: float | None = None


class Place(BaseModel):
    """An airport on the map. One missing from the reference data has only its code."""

    iata: str
    name: str | None = None
    city: str | None = None
    country: str | None = None
    lat: float | None = None
    lon: float | None = None


class CheaperNearby(BaseModel):
    origin: str
    destination: str
    depart_date: str
    return_date: str
    price: float
    link: str


class Deal(FlightDetails, Ticket, DestinationPlace):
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
    cheaper_nearby: CheaperNearby | None
    is_travel_time: bool


class Fare(FlightDetails, Ticket):
    origin: str
    destination: str
    depart_date: str
    return_date: str
    price: float
    expected: float | None
    z: float | None
    state: str
    last_seen: int
    carrier: str | None
    source: str
    cabin: str


class StoredFare(Fare):
    first_seen: int


class RadarFare(Fare, DestinationPlace):
    pass


class OneWayPair(BaseModel):
    """A round trip on two one-way tickets. The gap lies between landing and the way back."""

    way_out: RadarFare
    way_back: RadarFare
    nights: int
    price: float
    price_with_bags: float
    gap_km: int


class FareSearch(BaseModel):
    """The cheapest fares that fit a filter, how many fit, and the live searches under way."""

    total: int
    fares: list[RadarFare]
    one_way_pairs: list[OneWayPair]
    open_jaws: list[OneWayPair]
    progress: Progress
    google_paused_until: int


class Throwaway(StoredFare, DestinationPlace):
    one_way_price: float
    seen_at: int


class Collapse(Ticket, DestinationPlace):
    id: int
    at: int
    origin: str
    destination: str
    cabin: str
    depart_date: str
    return_date: str
    price: float
    usual: float
    reason: str
    confirmed_one_way: float | None
    confirmed_round_trip: float | None
    checked_at: int | None


class CollapseSweep(BaseModel):
    hits: list[Collapse]
    cycle_age_s: int | None


class WatchedTrip(FlightDetails, Ticket, DestinationPlace):
    id: int
    rule_id: int
    rule: str
    max_price: float
    origin: str
    destination: str
    depart_date: str
    return_date: str
    price: float
    carrier: str | None
    cabin: str
    found_at: int
    alerted_price: float | None


class HuntCell(Ticket, DestinationPlace):
    rule_id: int
    depart_date: str
    return_date: str
    price: float
    origin: str
    destination: str
    t_depart: str
    flight_numbers: str
    searched_at: int


class Hunt(BaseModel):
    id: int
    name: str
    max_price: float
    searched: int
    cheapest: list[HuntCell]
    splits: list[SplitPlan]


class TripLeg(BaseModel):
    """One direction of a trip. Its price is given when it is a ticket of its own."""

    origin: str
    destination: str
    date: str
    t_depart: str
    zone: str
    flight_numbers: str
    link: str
    price: float | None = None


class CompleteTrip(BaseModel):
    kind: str
    total: float
    typical: float | None
    out: TripLeg
    back: TripLeg | None
    nights: int | None
    airlines: str
    bag_fees: int
    seen_at: int
    link: str
    city: str


class GroupBest(BaseModel):
    group: str
    trips: list[CompleteTrip]


class SeasonMonth(BaseModel):
    """The change is the share by which prices differ from the yearly level."""

    month: str
    change: float | None
    trips: int


class GroupSeason(BaseModel):
    group: str
    months: list[SeasonMonth]


class HiddenCity(BaseModel):
    """The airline of a hidden-city fare and the place where the traveller gets off."""

    airline: str
    city: str
    country: str


class HiddenCityFare(HiddenCity):
    id: int
    origin: str
    hidden_destination: str
    ticketed_destination: str
    depart_date: str
    price: float
    direct_price: float
    saving: float
    carrier: str | None
    via: str
    first_seen: int
    last_seen: int


class HiddenCityTrip(HiddenCityFare):
    nights: int
    return_date: str
    total: float
    round_trip_price: float
    back_price: float
    back_origin: str
    back_destination: str
    back_carrier: str | None
    back_airline: str
    back_t_depart: str
    back_zone: str
    back_flight_numbers: str


class HiddenCityBoard(BaseModel):
    trips: list[HiddenCityTrip]
    one_ways: list[HiddenCityFare]


class GatewayLeg(BaseModel):
    """The round trip between home and the gateway."""

    origin: str
    depart_date: str
    return_date: str
    price: float
    airline: str
    link: str


class HomeFare(BaseModel):
    """The cheapest round trip from home, on its own dates."""

    origin: str
    depart_date: str
    return_date: str
    price: float


class GatewayTrip(BaseModel):
    gateway: str
    destination: str
    city: str
    country: str
    depart_date: str
    return_date: str
    nights: int
    price: float
    airline: str
    link: str
    leg: GatewayLeg
    total: float
    saving: float
    from_home: HomeFare


class AirportMatch(BaseModel):
    iata: str
    city: str
    country: str
    name: str


class Group(BaseModel):
    id: int
    name: str
    role: str
    spec: str
    weight: float
    enabled: bool
    airports: list[str]
    places: list[Place]
    unresolved: list[str]


class Resolution(BaseModel):
    airports: list[str]
    unresolved: list[str]


class WatchRule(BaseModel):
    """A rule as it is stored, so enabled is 0 or 1."""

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
    matches: int
    best: float | None


class Booking(BaseModel):
    """A trip already paid for. The lowest prices are missing until its first search."""

    id: int
    name: str
    origin: str
    destination: str
    depart_date: str
    return_date: str
    cabin: str
    airline: str
    paid: float
    price: float | None
    price_airline: str
    own_price: float | None
    hours_to_cancel: int
    checked_at: int
    link: str


class Overview(BaseModel):
    deals_live: int
    deals_candidate: int
    mistakes_live: int
    fares_live: int
    routes: int
    skiplags: int
    probes_today: int
    google_today: int
    daily_budget: int
    jobs_queued: int
    scan_enabled: bool
    alerts_configured: bool
    now: int


class RouteStat(BaseModel):
    n: int
    median: float
    min_price: float
    expected: float
    google_range: tuple[float, float] | None


class HistoryDay(BaseModel):
    day: str
    kind: str
    low: float
    mean: float
    n: int


class PricePoint(BaseModel):
    at: int
    price: float


class TripHistory(BaseModel):
    fare: StoredFare
    points: list[PricePoint]


class Timing(BaseModel):
    fare: StoredFare
    curve: BookingCurve
    signal: DropSignal | None


class RouteTiming(BaseModel):
    """The timing of the cheapest fare of each kind, for the kinds the model can judge."""

    available: bool
    rt: Timing | None = None
    ow: Timing | None = None


class TrackedFlight(FlightDetails, Ticket):
    id: int
    origin: str
    destination: str
    depart_date: str
    return_date: str
    cabin: str
    carrier: str | None
    first_price: float
    first_seen: int
    last_price: float
    last_seen: int
    low_price: float
    price_changes: int
    price: float


class RouteData(BaseModel):
    origin: Place
    destination: Place
    distance_km: float | None
    stats: dict[str, RouteStat]
    trip_history: TripHistory | None
    round_trips: list[StoredFare]
    one_ways: list[StoredFare]
    flights: list[TrackedFlight]
    lengths: list[LengthOption]
    history: list[HistoryDay]
    timing: RouteTiming
    sweep: Progress


class Queued(BaseModel):
    queued: int


class ChainScan(BaseModel):
    queued: int
    tag: str


class ProviderStatus(BaseModel):
    provider: str
    probes: int
    ok: int
    avg_ms: float
    quotes: int
    last_answer_at: int | None
    blocked_for_s: int


class QueuedJobs(BaseModel):
    tag: str
    queued: int


class Health(BaseModel):
    """Whether every scanner lane made progress lately."""

    ok: bool
    lanes: list[LaneHealth]


class SystemData(BaseModel):
    providers: list[ProviderStatus]
    recent: list[LoggedProbe]
    arms: list[ArmRecord]
    arm_count: int
    arms_run: int
    jobs: list[QueuedJobs]
    models: list[ModelRun]
    priors: list[FittedPrior]
    travelpayouts_configured: bool
    audit: list[MatchRate]
    deal_outcomes: list[DealOutcomes]


class Recall(BaseModel):
    rows: list[RecallRow]
    summary: dict[str, int]
    causes: dict[str, int]
