import type { CompleteTrip, Deal, RadarFare, TripLeg } from '../lib/types';

const FLIGHT = {
  stops: 0,
  duration_min: 150,
  via: '',
  t_depart: '08:30',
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
    ...overrides,
  };
}

export function tripLeg(overrides: Partial<TripLeg> = {}): TripLeg {
  return {
    origin: 'LAX',
    destination: 'SEA',
    date: '2026-03-07',
    t_depart: '08:30',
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
    link: 'https://example.test/both',
    ...overrides,
  };
}
