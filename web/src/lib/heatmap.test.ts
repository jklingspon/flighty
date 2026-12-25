import { describe, expect, it } from 'vitest';
import { fare } from '../test/fixtures';
import { cheapness, priceRange, rampColor, toCells } from './heatmap';

const RAMP = ['dearest', 'dear', 'middling', 'cheap', 'cheapest'];
const RANGE = { low: 100, high: 400 };

describe('toCells', () => {
  it('pairs each fare with the nights between its dates', () => {
    const weekAway = fare({ depart_date: '2026-12-28', return_date: '2027-01-04' });
    const weekend = fare({ depart_date: '2026-03-06', return_date: '2026-03-08' });
    expect(toCells([weekAway, weekend])).toEqual([
      { fare: weekAway, nights: 7 },
      { fare: weekend, nights: 2 },
    ]);
  });
});

describe('priceRange', () => {
  it('spans the cheapest and dearest fare', () => {
    const fares = [fare({ price: 240 }), fare({ price: 99 }), fare({ price: 410 })];
    expect(priceRange(fares)).toEqual({ low: 99, high: 410 });
  });
});

describe('cheapness', () => {
  it('is one at the lowest price and zero at the highest', () => {
    expect(cheapness(100, RANGE)).toBe(1);
    expect(cheapness(400, RANGE)).toBe(0);
  });

  it('is halfway at the geometric middle of the range', () => {
    expect(cheapness(200, RANGE)).toBeCloseTo(0.5);
  });

  it('calls every fare cheap when all cost the same', () => {
    expect(cheapness(250, { low: 250, high: 250 })).toBe(1);
  });
});

describe('rampColor', () => {
  it('gives the ends of the ramp to the ends of the range', () => {
    expect(rampColor(400, RANGE, RAMP)).toBe('dearest');
    expect(rampColor(100, RANGE, RAMP)).toBe('cheapest');
  });

  it('steps through the ramp on a log scale', () => {
    expect(rampColor(200, RANGE, RAMP)).toBe('middling');
    expect(rampColor(390, RANGE, RAMP)).toBe('dearest');
    expect(rampColor(140, RANGE, RAMP)).toBe('cheap');
  });
});
