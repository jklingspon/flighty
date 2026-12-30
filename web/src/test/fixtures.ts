import type {
  Booking,
  Collapse,
  CompleteTrip,
  ChainSolution,
  Deal,
  Fare,
  GatewayTrip,
  Group,
  HiddenCityBoard,
  HiddenCityFare,
  Hunt,
  Overview,
  RadarFare,
  Recall,
  RecallRow,
  RouteData,
  Settings,
  SplitPart,
  StoredWatchRule,
  SystemData,
  Throwaway,
  Timing,
  Tip,
  TrackedFlight,
  TripLeg,
  WatchedTrip,
} from '../lib/types';

type HiddenCityTrip = HiddenCityBoard['trips'][number];
type HuntCell = Hunt['cheapest'][number];
type ChainLeg = ChainSolution['itineraries'][number]['legs'][number];

const FLIGHT = {
  stops: 0,
  duration_min: 150,
  via: '',
  t_depart: '08:30',
  zone: 'PST',
  flight_numbers: 'AS 331',
};

const TICKET = {
  airline: 'Alaska',
  nights: 7,
  link: 'https://example.test/book',
  bag_fee: 0,
};

export function fare(overrides: Partial<RadarFare> = {}): RadarFare {
  return {
    ...FLIGHT,
    ...TICKET,
    origin: 'LAX',
    destination: 'SEA',
    depart_date: '2026-03-07',
    return_date: '2026-03-14',
    price: 180,
    expected: 240,
    z: -1.2,
    state: 'live',
    last_seen: 0,
    source: 'google',
    cabin: 'economy',
    ...overrides,
  };
}

export function oneWayFare(overrides: Partial<Fare> = {}): Fare {
  return fare({ return_date: '', nights: null, price: 90, expected: 120, ...overrides });
}

export function deal(overrides: Partial<Deal> = {}): Deal {
  return {
    ...FLIGHT,
    ...TICKET,
    id: 1,
    origin: 'LAX',
    destination: 'NRT',
    city: 'Tokyo',
    country: 'Japan',
    kind: 'rt',
    depart_date: '2026-03-07',
    return_date: '2026-03-14',
    price: 480,
    expected: 800,
    z: -2.6,
    tier: 'deal',
    state: 'live',
    cabin: 'economy',
    created_at: 0,
    verified_at: null,
    expired_at: null,
    expiry_reason: '',
    expired_price: null,
    cheaper_nearby: null,
    is_travel_time: true,
    ...overrides,
  };
}

export function tripLeg(overrides: Partial<TripLeg> = {}): TripLeg {
  return {
    origin: 'LAX',
    destination: 'SEA',
    date: '2026-03-07',
    t_depart: '08:30',
    zone: 'PST',
    flight_numbers: 'AS 331',
    link: 'https://example.test/out',
    ...overrides,
  };
}

export function completeTrip(overrides: Partial<CompleteTrip> = {}): CompleteTrip {
  return {
    kind: 'round trip',
    total: 200,
    typical: 250,
    out: tripLeg(),
    back: tripLeg({ origin: 'SEA', destination: 'LAX', date: '2026-03-14', t_depart: '17:05' }),
    nights: 7,
    airlines: 'Alaska',
    bag_fees: 0,
    seen_at: 0,
    link: 'https://example.test/both',
    ...overrides,
  };
}

export function tip(overrides: Partial<Tip> = {}): Tip {
  return {
    id: 1,
    source: 'Fare Notes',
    title: 'Los Angeles to Tokyo from $480 round trip',
    link: 'https://example.test/tip',
    published_at: 0,
    matched: '',
    destinations: '',
    mistake: 0,
    ...overrides,
  };
}

export function collapse(overrides: Partial<Collapse> = {}): Collapse {
  return {
    id: 1,
    at: 0,
    origin: 'LAX',
    destination: 'LIS',
    city: 'Lisbon',
    cabin: 'business',
    depart_date: '2026-05-02',
    return_date: '',
    price: 900,
    usual: 2400,
    reason: 'half its usual sweep price or less',
    confirmed_one_way: null,
    confirmed_round_trip: null,
    checked_at: null,
    link: 'https://example.test/collapse',
    ...overrides,
  };
}

export function hunt(overrides: Partial<Hunt> = {}): Hunt {
  return {
    id: 1,
    name: 'Japan in spring',
    max_price: 700,
    searched: 42,
    cheapest: [],
    splits: [],
    ...overrides,
  };
}

export function huntCell(overrides: Partial<HuntCell> = {}): HuntCell {
  return {
    depart_date: '2026-03-07',
    return_date: '2026-03-14',
    price: 640,
    origin: 'LAX',
    destination: 'NRT',
    t_depart: '11:15',
    zone: 'PST',
    flight_numbers: 'NH 105',
    link: 'https://example.test/cell',
    ...overrides,
  };
}

export function splitPart(overrides: Partial<SplitPart> = {}): SplitPart {
  return {
    price: 200,
    origin: 'LAX',
    destination: 'HNL',
    part_depart: '2026-03-07',
    part_return: '',
    t_depart: '09:00',
    zone: 'PST',
    flight_numbers: 'HA 3',
    ...overrides,
  };
}

export function watchedTrip(overrides: Partial<WatchedTrip> = {}): WatchedTrip {
  return {
    ...FLIGHT,
    ...TICKET,
    id: 1,
    rule: 'Japan in spring',
    origin: 'LAX',
    destination: 'NRT',
    city: 'Tokyo',
    depart_date: '2026-03-07',
    return_date: '2026-03-14',
    price: 640,
    cabin: 'economy',
    found_at: 0,
    ...overrides,
  };
}

export function hiddenCityFare(overrides: Partial<HiddenCityFare> = {}): HiddenCityFare {
  return {
    id: 1,
    origin: 'LAX',
    hidden_destination: 'DEN',
    ticketed_destination: 'ORD',
    depart_date: '2026-04-10',
    price: 89,
    direct_price: 160,
    saving: 0.44,
    airline: 'United',
    via: '',
    city: 'Denver',
    country: 'United States',
    last_seen: 0,
    ...overrides,
  };
}

export function hiddenCityTrip(overrides: Partial<HiddenCityTrip> = {}): HiddenCityTrip {
  return {
    ...hiddenCityFare(),
    saving: 120,
    nights: 4,
    return_date: '2026-04-14',
    total: 170,
    round_trip_price: 290,
    back_price: 81,
    back_origin: 'DEN',
    back_destination: 'LAX',
    back_airline: 'Frontier',
    back_t_depart: '18:40',
    back_zone: 'MST',
    back_flight_numbers: 'F9 501',
    ...overrides,
  };
}

export function booking(overrides: Partial<Booking> = {}): Booking {
  return {
    id: 1,
    name: 'Tokyo in spring',
    origin: 'LAX',
    destination: 'NRT',
    depart_date: '2026-04-10',
    return_date: '2026-04-20',
    cabin: 'economy',
    airline: 'Delta',
    paid: 900,
    price: 700,
    price_airline: 'ZIPAIR',
    own_price: 880,
    hours_to_cancel: 5,
    checked_at: 0,
    link: 'https://example.com/tokyo',
    ...overrides,
  };
}

export function gatewayTrip(overrides: Partial<GatewayTrip> = {}): GatewayTrip {
  return {
    gateway: 'SEA',
    destination: 'DUB',
    city: 'Dublin',
    country: 'Ireland',
    depart_date: '2026-04-10',
    return_date: '2026-04-20',
    nights: 10,
    price: 543,
    airline: 'Icelandair',
    link: 'https://example.com/long',
    leg: {
      origin: 'LAX',
      depart_date: '2026-04-09',
      return_date: '2026-04-21',
      price: 90,
      airline: 'Alaska',
      link: 'https://example.com/leg',
    },
    total: 633,
    saving: 141,
    from_home: {
      origin: 'LAX',
      depart_date: '2026-05-03',
      return_date: '2026-05-12',
      price: 774,
    },
    ...overrides,
  };
}

export function throwaway(overrides: Partial<Throwaway> = {}): Throwaway {
  return {
    ...fare({ city: 'Seattle', country: 'United States' }),
    one_way_price: 260,
    seen_at: 0,
    ...overrides,
  };
}

export function group(overrides: Partial<Group> = {}): Group {
  return {
    id: 1,
    name: 'Home',
    role: 'origin',
    spec: 'SAN, LAX',
    weight: 2,
    enabled: true,
    airports: ['SAN', 'LAX'],
    unresolved: [],
    places: [
      { iata: 'SAN', lat: 32.73, lon: -117.19 },
      { iata: 'LAX', lat: 33.94, lon: -118.41 },
    ],
    ...overrides,
  };
}

export function storedWatchRule(overrides: Partial<StoredWatchRule> = {}): StoredWatchRule {
  return {
    id: 1,
    name: 'Japan in spring',
    origins: 'SAN, LAX',
    destinations: 'Tokyo, Osaka',
    trip: 'rt',
    depart_from: '2026-03-01',
    depart_to: '2026-04-30',
    min_nights: 7,
    max_nights: 14,
    max_price: 700,
    return_by: '',
    weekdays: '',
    leave_after: '',
    leave_before: '',
    max_hours: 0,
    avoid_airlines: '',
    with_bag: 0,
    max_stops: 1,
    enabled: 1,
    matches: 0,
    best: null,
    ...overrides,
  };
}

export function settings(overrides: Settings = {}): Settings {
  return {
    'scan.enabled': true,
    'scan.daily_budget': 400,
    'alert.ntfy_url': 'https://example.test/ntfy',
    ...overrides,
  };
}

export function trackedFlight(overrides: Partial<TrackedFlight> = {}): TrackedFlight {
  return {
    ...FLIGHT,
    id: 1,
    depart_date: '2026-03-07',
    return_date: '2026-03-14',
    airline: 'Alaska',
    first_price: 220,
    first_seen: 0,
    last_price: 180,
    last_seen: 0,
    low_price: 170,
    price_changes: 3,
    link: 'https://example.test/flight',
    ...overrides,
  };
}

export function timing(overrides: Partial<Timing> = {}): Timing {
  return {
    curve: {
      points: [
        { lead_days: 60, low: 170, typical: 210, high: 260 },
        { lead_days: 30, low: 160, typical: 190, high: 240 },
        { lead_days: 7, low: 200, typical: 250, high: 320 },
      ],
      best_window: { from_lead_days: 45, to_lead_days: 21 },
    },
    signal: { verdict: 'buy', drop_rate: 0.12, backtested: 40 },
    ...overrides,
  };
}

export function routeData(overrides: Partial<RouteData> = {}): RouteData {
  return {
    origin: { city: 'Los Angeles', country: 'United States' },
    destination: { city: 'Seattle', country: 'United States' },
    distance_km: 1539.6,
    stats: {},
    trip_history: null,
    round_trips: [],
    one_ways: [],
    flights: [],
    lengths: [],
    history: [],
    timing: {},
    sweep: { queued: 0 },
    ...overrides,
  };
}

export function chainLeg(overrides: Partial<ChainLeg> = {}): ChainLeg {
  return {
    ...FLIGHT,
    origin: 'LAX',
    destination: 'SEA',
    date: '2026-06-01',
    price: 79,
    airline: 'Alaska',
    bag_fee: 0,
    link: 'https://example.test/leg',
    ...overrides,
  };
}

export function chainSolution(overrides: Partial<ChainSolution> = {}): ChainSolution {
  return {
    coverage: { known: 5, needed: 6 },
    itineraries: [],
    progress: { queued: 0 },
    ...overrides,
  };
}

export function systemData(overrides: Partial<SystemData> = {}): SystemData {
  return {
    providers: [],
    recent: [],
    arms: [],
    arm_count: 1200,
    arms_run: 300,
    jobs: [],
    models: [],
    priors: [],
    travelpayouts_configured: false,
    audit: [],
    deal_outcomes: [],
    ...overrides,
  };
}

export function recall(overrides: Partial<Recall> = {}): Recall {
  return { rows: [], summary: {}, causes: {}, ...overrides };
}

export function recallRow(overrides: Partial<RecallRow> = {}): RecallRow {
  return {
    title: 'Tokyo from $480',
    link: 'https://example.test/tokyo',
    posted_at: 0,
    outcome: 'missed',
    delay_s: null,
    cause: null,
    ...overrides,
  };
}

export function overview(overrides: Partial<Overview> = {}): Overview {
  return {
    deals_live: 3,
    deals_candidate: 2,
    mistakes_live: 0,
    fares_live: 12840,
    routes: 1310,
    skiplags: 17,
    google_today: 120,
    daily_budget: 400,
    jobs_queued: 9,
    scan_enabled: true,
    alerts_configured: true,
    ...overrides,
  };
}
