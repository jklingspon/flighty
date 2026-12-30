export type TripKind = 'ow' | 'rt';

export type FlightDetails = {
  stops: number | null;
  duration_min: number | null;
  via: string;
  t_depart: string;
  zone: string;
  flight_numbers: string;
};

type Ticket = {
  airline: string;
  nights: number | null;
  link: string;
  bag_fee: number;
};

type DestinationPlace = {
  city?: string;
  country?: string;
  continent?: string;
  lat?: number;
  lon?: number;
};

export type Deal = FlightDetails &
  Ticket &
  DestinationPlace & {
    id: number;
    origin: string;
    destination: string;
    kind: TripKind;
    depart_date: string;
    return_date: string;
    price: number;
    expected: number;
    z: number;
    tier: 'deal' | 'mistake';
    state: 'candidate' | 'live' | 'expired';
    cabin: string;
    created_at: number;
    verified_at: number | null;
    expired_at: number | null;
    expiry_reason: string;
    expired_price: number | null;
    cheaper_nearby: { origin: string; price: number; link: string } | null;
    is_travel_time: boolean;
  };

export type Fare = FlightDetails &
  Ticket & {
    origin: string;
    destination: string;
    depart_date: string;
    return_date: string;
    price: number;
    expected: number | null;
    z: number | null;
    state: 'live' | 'stale';
    last_seen: number;
    source: string;
    cabin: string;
  };

export type RadarFare = Fare & DestinationPlace;

export type OneWayPair = {
  way_out: RadarFare;
  way_back: RadarFare;
  nights: number;
  price: number;
  price_with_bags: number;
  gap_km: number;
};

export type FareSearch = {
  total: number;
  fares: RadarFare[];
  one_way_pairs: OneWayPair[];
  open_jaws: OneWayPair[];
  progress: { queued: number; finished: number };
  google_paused_until: number;
};

export type Throwaway = RadarFare & { one_way_price: number; seen_at: number };

export type Tip = {
  id: number;
  source: string;
  title: string;
  link: string;
  published_at: number;
  matched: string;
  destinations: string;
  mistake: number;
};

export type Collapse = {
  id: number;
  at: number;
  origin: string;
  destination: string;
  city?: string;
  cabin: string;
  depart_date: string;
  return_date: string;
  price: number;
  usual: number;
  reason: string;
  confirmed_one_way: number | null;
  confirmed_round_trip: number | null;
  checked_at: number | null;
  link: string;
};

export type CollapseSweep = { hits: Collapse[]; cycle_age_s: number | null };

export type WatchedTrip = FlightDetails &
  Ticket & {
    id: number;
    rule: string;
    origin: string;
    destination: string;
    city?: string;
    depart_date: string;
    return_date: string;
    price: number;
    cabin: string;
    found_at: number;
  };

type HuntCell = {
  depart_date: string;
  return_date: string;
  price: number;
  origin: string;
  destination: string;
  t_depart: string;
  zone: string;
  flight_numbers: string;
  link: string;
};

export type SplitPart = {
  price: number;
  origin: string;
  destination: string;
  part_depart: string;
  part_return: string;
  t_depart: string;
  zone: string;
  flight_numbers: string;
};

export type SplitPlan = {
  plan: string;
  total: number;
  through_price: number;
  saving: number;
  parts: SplitPart[];
};

export type Hunt = {
  id: number;
  name: string;
  max_price: number;
  searched: number;
  cheapest: HuntCell[];
  splits: SplitPlan[];
};

export type TripLeg = {
  origin: string;
  destination: string;
  date: string;
  t_depart: string;
  zone: string;
  flight_numbers: string;
  link: string;
  price?: number;
};

export type CompleteTrip = {
  kind: string;
  total: number;
  typical: number | null;
  out: TripLeg;
  back: TripLeg | null;
  nights: number | null;
  airlines: string;
  bag_fees: number;
  seen_at: number;
  link: string;
};

export type GroupBest = { group: string; trips: CompleteTrip[] };

export type HiddenCityFare = {
  id: number;
  origin: string;
  hidden_destination: string;
  ticketed_destination: string;
  depart_date: string;
  price: number;
  direct_price: number;
  saving: number;
  airline: string;
  via: string;
  city: string;
  country: string;
  last_seen: number;
};

type HiddenCityTrip = HiddenCityFare & {
  nights: number;
  return_date: string;
  total: number;
  round_trip_price: number;
  back_price: number;
  back_origin: string;
  back_destination: string;
  back_airline: string;
  back_t_depart: string;
  back_zone: string;
  back_flight_numbers: string;
};

export type HiddenCityBoard = { trips: HiddenCityTrip[]; one_ways: HiddenCityFare[] };

export type GatewayTrip = {
  gateway: string;
  destination: string;
  city: string;
  country: string;
  depart_date: string;
  return_date: string;
  nights: number;
  price: number;
  airline: string;
  link: string;
  leg: {
    origin: string;
    depart_date: string;
    return_date: string;
    price: number;
    airline: string;
    link: string;
  };
  total: number;
  saving: number;
  from_home: { origin: string; depart_date: string; return_date: string; price: number };
};

export type Booking = {
  id: number;
  name: string;
  origin: string;
  destination: string;
  depart_date: string;
  return_date: string;
  cabin: string;
  airline: string;
  paid: number;
  price: number | null;
  price_airline: string;
  own_price: number | null;
  hours_to_cancel: number;
  checked_at: number;
  link: string;
};

export type Airport = { iata: string; lat: number; lon: number };

export type GroupRole = 'origin' | 'destination';

export type Group = {
  id: number;
  name: string;
  role: GroupRole;
  spec: string;
  weight: number;
  enabled: boolean;
  airports: string[];
  unresolved: string[];
  places: Airport[];
};

export type GroupDraft = Pick<Group, 'name' | 'role' | 'spec' | 'weight' | 'enabled'> & {
  id: null;
};

type WatchRuleFields = {
  name: string;
  origins: string;
  destinations: string;
  trip: 'any' | TripKind;
  depart_from: string;
  depart_to: string;
  min_nights: number;
  max_nights: number;
  max_price: number;
  max_stops: number;
  enabled: boolean;
  return_by: string;
  weekdays: string;
  leave_after: string;
  leave_before: string;
  max_hours: number;
  avoid_airlines: string;
  with_bag: boolean;
};

export type WatchRule = WatchRuleFields & { id: number; matches: number; best: number | null };

export type WatchRuleDraft = WatchRuleFields & { id: null };

export type StoredWatchRule = Omit<WatchRule, 'enabled' | 'with_bag'> & {
  enabled: number;
  with_bag: number;
};

export type SettingValue = string | number | boolean;

export type Settings = Record<string, SettingValue>;

export type Overview = {
  deals_live: number;
  deals_candidate: number;
  mistakes_live: number;
  fares_live: number;
  routes: number;
  skiplags: number;
  google_today: number;
  daily_budget: number;
  jobs_queued: number;
  scan_enabled: boolean;
  alerts_configured: boolean;
};

export type SeasonMonth = { month: string; change: number | null; trips: number };

export type GroupSeason = { group: string; months: SeasonMonth[] };

type RoutePlace = { city?: string; country?: string };

export type RouteStat = {
  n: number;
  min_price: number;
  expected: number;
  google_range: [number, number] | null;
};

export type TripLength = {
  nights: number;
  price: number;
  depart_date: string;
  return_date: string;
  well_priced: boolean;
};

export type HistoryDay = { day: string; kind: TripKind; low: number };

export type TripHistory = { fare: Fare; points: { at: number; price: number }[] };

export type CurvePoint = { lead_days: number; low: number; typical: number; high: number };

export type BestWindow = { from_lead_days: number; to_lead_days: number };

export type Timing = {
  curve: { points: CurvePoint[]; best_window: BestWindow | null };
  signal: { verdict: 'buy' | 'hold' | 'wait'; drop_rate: number; backtested: number } | null;
};

export type TrackedFlight = FlightDetails & {
  id: number;
  depart_date: string;
  return_date: string;
  airline: string;
  first_price: number;
  first_seen: number;
  last_price: number;
  last_seen: number;
  low_price: number;
  price_changes: number;
  link: string;
};

export type RouteData = {
  origin: RoutePlace;
  destination: RoutePlace;
  distance_km: number | null;
  stats: Partial<Record<TripKind, RouteStat>>;
  trip_history: TripHistory | null;
  round_trips: Fare[];
  one_ways: Fare[];
  flights: TrackedFlight[];
  lengths: TripLength[];
  history: HistoryDay[];
  timing: { rt?: Timing; ow?: Timing };
  sweep: { queued: number };
};

type ChainStop = { spec: string; min_nights: number; max_nights: number };

export type ChainPlan = { home: string; stops: ChainStop[]; start: string; end: string };

type ChainLeg = FlightDetails & {
  origin: string;
  destination: string;
  date: string;
  price: number;
  airline: string;
  bag_fee: number;
  link: string;
};

type Itinerary = { total: number; bag_fees: number; order: string[]; legs: ChainLeg[] };

export type ChainSolution = {
  coverage: { known: number; needed: number };
  itineraries: Itinerary[];
  progress: { queued: number };
};

type ProviderStatus = {
  provider: string;
  probes: number;
  ok: number;
  avg_ms: number;
  last_answer_at: number | null;
  blocked_for_s: number;
};

export type Probe = {
  id: number;
  at: number;
  provider: string;
  purpose: string;
  label: string;
  ok: number;
  quotes: number;
  elapsed_ms: number;
  error: string;
};

export type ScanArm = {
  id: string;
  runs: number;
  hits: number;
  alpha: number;
  beta: number;
  last_run: number;
};

export type QueuedJobs = { tag: string; queued: number };

export type TimingModel = {
  trained_at: number;
  rows: number;
  mae_model: number;
  mae_baseline: number;
};

export type DistancePrior = { kind: string; slope: number; sigma: number; n: number };

export type SourceAudit = {
  source: string;
  kind: TripKind;
  checks: number;
  rate: number;
  trusted: boolean;
  last_at: number;
};

export type SystemData = {
  providers: ProviderStatus[];
  recent: Probe[];
  arms: ScanArm[];
  arm_count: number;
  arms_run: number;
  jobs: QueuedJobs[];
  models: TimingModel[];
  priors: DistancePrior[];
  travelpayouts_configured: boolean;
  audit: SourceAudit[];
  deal_outcomes: DealOutcomes[];
};

export type DealOutcomes = {
  tier: string;
  source: string;
  opened: number;
  confirmed: number;
  expired_unconfirmed: number;
  unchecked: number;
  median_life_s: number | null;
};

export type RecallRow = {
  title: string;
  link: string;
  posted_at: number;
  outcome: string;
  delay_s: number | null;
  cause: {
    tip_id: number;
    trip: string;
    cover: string;
    cover_age_s: number | null;
    seen_price: number | null;
    seen_z: number | null;
    cause: string;
    judged_at: number;
  } | null;
};

export type Recall = {
  rows: RecallRow[];
  summary: Record<string, number>;
  causes: Record<string, number>;
};
