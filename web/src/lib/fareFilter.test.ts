import { describe, expect, it } from 'vitest';
import { filledIn, fromQuery, NO_FILTER, toggleWeekday, toQuery } from './fareFilter';

const JAPAN = { ...NO_FILTER, destinations: 'Japan', min_nights: 7, max_stops: 0 };

describe('filledIn', () => {
  it('leaves out blank fields and keeps a limit of zero', () => {
    expect(filledIn(JAPAN)).toEqual({
      destinations: 'Japan',
      trip: 'rt',
      min_nights: 7,
      max_stops: 0,
      per: 'flight',
    });
  });
});

describe('fromQuery', () => {
  it('reads back what toQuery wrote', () => {
    const filter = { ...JAPAN, origins: 'SAN, LAX', weekdays: 'fri, sat' };
    expect(fromQuery(toQuery(filter))).toEqual(filter);
  });

  it('ignores fields it does not know', () => {
    expect(fromQuery('colour=red')).toEqual(NO_FILTER);
  });
});

describe('toggleWeekday', () => {
  it('adds a day in the order of the week and takes it off again', () => {
    expect(toggleWeekday('sat', 'mon')).toBe('mon, sat');
    expect(toggleWeekday('mon, sat', 'mon')).toBe('sat');
  });
});
