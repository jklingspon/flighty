import { afterEach, describe, expect, it, vi } from 'vitest';
import { epochDaysOf, isoDateOnDay, isoDaysFromNow, nightsBetween, secondsToDays } from './dates';

afterEach(() => {
  vi.useRealTimers();
});

describe('epoch days', () => {
  it('counts whole days from the start of 1970', () => {
    expect(epochDaysOf('1970-01-01')).toBe(0);
    expect(epochDaysOf('1970-01-02')).toBe(1);
  });

  it('converts a day count back to the same date', () => {
    expect(isoDateOnDay(epochDaysOf('2028-02-29'))).toBe('2028-02-29');
  });

  it('places a moment inside a day on that date', () => {
    expect(isoDateOnDay(epochDaysOf('2026-12-31') + 0.99)).toBe('2026-12-31');
  });

  it('expresses seconds as a fraction of a day', () => {
    expect(secondsToDays(43200)).toBe(0.5);
  });
});

describe('nightsBetween', () => {
  it('counts the nights of a stay', () => {
    expect(nightsBetween('2026-03-07', '2026-03-14')).toBe(7);
  });

  it('counts across the end of a year', () => {
    expect(nightsBetween('2026-12-30', '2027-01-02')).toBe(3);
  });

  it('counts the leap day', () => {
    expect(nightsBetween('2028-02-28', '2028-03-01')).toBe(2);
  });

  it('is zero for a same-day return', () => {
    expect(nightsBetween('2026-03-07', '2026-03-07')).toBe(0);
  });
});

describe('isoDaysFromNow', () => {
  it('gives the UTC date that many days ahead', () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2026-12-31T23:30:00Z'));
    expect(isoDaysFromNow(0)).toBe('2026-12-31');
    expect(isoDaysFromNow(1)).toBe('2027-01-01');
    expect(isoDaysFromNow(45)).toBe('2027-02-14');
  });
});
