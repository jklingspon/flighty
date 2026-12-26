import { describe, expect, it } from 'vitest';
import { monthName, monthsFrom, seasonTone } from './seasons';

describe('monthsFrom', () => {
  it('lists twelve months and wraps around the end of the year', () => {
    const months = monthsFrom(10);
    expect(months.slice(0, 3)).toEqual(['11', '12', '01']);
    expect(new Set(months).size).toBe(12);
  });
});

describe('monthName', () => {
  it('shortens the name', () => {
    expect(monthName('02')).toBe('Feb');
  });
});

describe('seasonTone', () => {
  it.each([
    [-0.2, 'cheapest'],
    [-0.08, 'cheap'],
    [0.01, 'usual'],
    [0.1, 'dear'],
    [0.4, 'dearest'],
  ])('calls a change of %f %s', (change, tone) => {
    expect(seasonTone(change)).toBe(tone);
  });
});
