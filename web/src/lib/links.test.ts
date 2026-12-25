import { describe, expect, it } from 'vitest';
import { skiplaggedLink } from './links';
import type { HiddenCityFare } from './types';

const FARE: HiddenCityFare = {
  id: 7,
  origin: 'LAX',
  hidden_destination: 'DEN',
  ticketed_destination: 'ORD',
  depart_date: '2026-03-07',
  price: 89,
  direct_price: 160,
  saving: 0.44,
  airline: 'United',
  via: 'DEN:55',
  city: 'Denver',
  country: 'United States',
  last_seen: 0,
};

describe('skiplaggedLink', () => {
  it('opens the search for the city flown to on the departure date', () => {
    expect(skiplaggedLink(FARE)).toBe('https://skiplagged.com/flights/LAX/DEN/2026-03-07');
  });

  it('leaves the ticketed destination out', () => {
    expect(skiplaggedLink(FARE)).not.toContain('ORD');
  });
});
