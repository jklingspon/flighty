import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  age,
  bagNote,
  cabinLabel,
  clockLabel,
  dateRange,
  dayAndDate,
  departureSummary,
  flightSummary,
  layovers,
  monthDay,
  percent,
  percentBelow,
  routeLabel,
  shortDate,
  sourceLabel,
  stopsLabel,
  percentOrMissing,
  timeSpan,
  timeSpanOrMissing,
  tripKindName,
  tripLabel,
  usd,
  weekday,
  zScore,
} from './format';

const T_NOW = 1_800_000_000;
const MINUTE = 60;
const HOUR = 3600;
const DAY = 86400;

describe('usd', () => {
  it('rounds to whole dollars and groups thousands', () => {
    expect(usd(1234.5)).toBe('$1,235');
  });

  it('prints zero as a price', () => {
    expect(usd(0)).toBe('$0');
  });

  it('marks a missing amount', () => {
    expect(usd(null)).toBe('-');
  });
});

describe('percent', () => {
  it.each([
    [0, '0%'],
    [0.256, '26%'],
    [1, '100%'],
    [-0.2, '-20%'],
  ])('prints a share of %s as %s', (share, printed) => {
    expect(percent(share)).toBe(printed);
  });
});

describe('percentOrMissing', () => {
  it('prints a known share and marks an unknown one', () => {
    expect(percentOrMissing(0.4)).toBe('40%');
    expect(percentOrMissing(null)).toBe('-');
  });
});

describe('percentBelow', () => {
  it('gives a fare under typical a minus sign', () => {
    expect(percentBelow({ price: 80, expected: 100 })).toBe('-20%');
  });

  it('gives a fare over typical a plus sign', () => {
    expect(percentBelow({ price: 130, expected: 100 })).toBe('+30%');
  });

  it('marks the difference as missing when the typical price is unknown', () => {
    expect(percentBelow({ price: 80, expected: null })).toBe('-');
  });
});

describe('zScore', () => {
  it('keeps one decimal', () => {
    expect(zScore(-2.36)).toBe('-2.4');
  });

  it('marks a missing score', () => {
    expect(zScore(null)).toBe('-');
  });
});

describe('age', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(T_NOW * 1000);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it.each([
    [0, '0s'],
    [MINUTE - 1, '59s'],
    [MINUTE, '1m'],
    [HOUR - 1, '59m'],
    [HOUR, '1h'],
    [DAY - 1, '23h'],
    [DAY, '1d'],
    [40 * DAY, '40d'],
  ])('prints %s seconds ago as %s', (elapsed, printed) => {
    expect(age(T_NOW - elapsed)).toBe(printed);
  });

  it('treats a moment in the future as now', () => {
    expect(age(T_NOW + HOUR)).toBe('0s');
  });

  it('marks a moment that was never recorded', () => {
    expect(age(0)).toBe('-');
  });
});

describe('timeSpan', () => {
  it.each([
    [0, '0m'],
    [90, '2m'],
    [HOUR, '1h'],
    [HOUR + HOUR / 2, '2h'],
    [DAY, '1d'],
    [2.4 * DAY, '2d'],
  ])('prints %s seconds as %s', (seconds, printed) => {
    expect(timeSpan(seconds)).toBe(printed);
  });
});

describe('timeSpanOrMissing', () => {
  it('prints a known span and marks an unknown one', () => {
    expect(timeSpanOrMissing(20 * 60)).toBe('20m');
    expect(timeSpanOrMissing(null)).toBe('-');
  });
});

describe('dates', () => {
  it('prints month, day and two-digit year', () => {
    expect(shortDate('2026-03-07')).toBe('03/07/26');
  });

  it('prints month and day', () => {
    expect(monthDay('2026-12-31')).toBe('12/31');
  });

  it.each([
    ['2026-03-07', 'Sat'],
    ['2026-12-31', 'Thu'],
    ['2027-01-01', 'Fri'],
    ['2028-02-29', 'Tue'],
  ])('names the weekday of %s as %s', (iso, name) => {
    expect(weekday(iso)).toBe(name);
  });

  it('joins weekday and date', () => {
    expect(dayAndDate('2026-03-07')).toBe('Sat 03/07/26');
  });
});

describe('dateRange', () => {
  it('prints both ends of a round trip', () => {
    const trip = { depart_date: '2026-12-31', return_date: '2027-01-01' };
    expect(dateRange(trip)).toBe('Thu 12/31/26 to Fri 01/01/27');
  });

  it('prints the departure alone for a one-way', () => {
    expect(dateRange({ depart_date: '2026-03-07', return_date: '' })).toBe('Sat 03/07/26');
  });
});

describe('clockLabel', () => {
  it.each([
    ['00:00', '12:00am'],
    ['00:05', '12:05am'],
    ['09:30', '9:30am'],
    ['11:59', '11:59am'],
    ['12:00', '12:00pm'],
    ['12:01', '12:01pm'],
    ['13:07', '1:07pm'],
    ['23:59', '11:59pm'],
  ])('prints %s as %s', (t_local, printed) => {
    expect(clockLabel(t_local)).toBe(printed);
  });

  it('prints nothing for an unknown departure', () => {
    expect(clockLabel('')).toBe('');
  });
});

describe('stopsLabel', () => {
  it('names a flight without stops', () => {
    expect(stopsLabel(0)).toBe('nonstop');
  });

  it('counts a stop', () => {
    expect(stopsLabel(1)).toBe('1 stop');
  });

  it('uses the plural from two stops', () => {
    expect(stopsLabel(2)).toBe('2 stops');
  });

  it('marks an unknown count', () => {
    expect(stopsLabel(null)).toBe('-');
  });
});

describe('layovers', () => {
  it('prints each airport with its wait', () => {
    expect(layovers('DEN:95,SLC:125')).toBe('DEN 1h 35m, SLC 2h 05m');
  });

  it('prints an airport alone when the wait is unknown', () => {
    expect(layovers('DEN:95,ORD')).toBe('DEN 1h 35m, ORD');
  });

  it('prints nothing for a direct flight', () => {
    expect(layovers('')).toBe('');
  });
});

describe('departureSummary', () => {
  it('gives the flight numbers, then the local departure time', () => {
    const flight = { flight_numbers: 'NH 105', t_depart: '11:15', zone: 'JST' };
    expect(departureSummary(flight)).toBe('NH 105, leaves 11:15am JST');
  });

  it('gives only the part that is known', () => {
    expect(departureSummary({ flight_numbers: '', t_depart: '18:40', zone: '' })).toBe(
      'leaves 6:40pm',
    );
    expect(departureSummary({ flight_numbers: 'HA 3', t_depart: '', zone: 'HST' })).toBe('HA 3');
    expect(departureSummary({ flight_numbers: '', t_depart: '', zone: 'HST' })).toBe('');
  });
});

describe('flightSummary', () => {
  const UNKNOWN_FLIGHT = {
    flight_numbers: '',
    t_depart: '',
    zone: 'PST',
    stops: null,
    duration_min: null,
    via: '',
  };

  it('lists every known detail in order', () => {
    const flight = {
      flight_numbers: 'AS 331',
      t_depart: '06:15',
      zone: 'PST',
      stops: 1,
      duration_min: 245,
      via: 'PDX:50',
    };
    expect(flightSummary(flight)).toBe('AS 331, leaves 6:15am PST, 1 stop, 4h 05m, via PDX 0h 50m');
  });

  it('keeps nonstop, which is a count of zero', () => {
    const flight = { ...UNKNOWN_FLIGHT, stops: 0, duration_min: 150 };
    expect(flightSummary(flight)).toBe('nonstop, 2h 30m');
  });

  it('is empty when nothing is known', () => {
    expect(flightSummary(UNKNOWN_FLIGHT)).toBe('');
  });
});

describe('labels', () => {
  it('joins origin and destination', () => {
    expect(routeLabel('LAX', 'SEA')).toBe('LAX > SEA');
  });

  it('renames known sources and passes others through', () => {
    expect(sourceLabel('google-explore')).toBe('explore');
    expect(sourceLabel('kiwi')).toBe('kiwi');
  });

  it('abbreviates known cabins and passes others through', () => {
    expect(cabinLabel('premium_economy')).toBe('prem');
    expect(cabinLabel('suite')).toBe('suite');
  });

  it('names both trip kinds', () => {
    expect(tripKindName('rt')).toBe('round trip');
    expect(tripKindName('ow')).toBe('one way');
  });
});

describe('tripLabel', () => {
  it('gives the nights of a round trip', () => {
    expect(tripLabel(5)).toBe('round trip, 5n');
  });

  it('reads no nights as a one-way', () => {
    expect(tripLabel(null)).toBe('one way');
    expect(tripLabel(0)).toBe('one way');
  });
});

describe('bagNote', () => {
  it('adds the carry-on fee', () => {
    expect(bagNote(35)).toBe('+$35 carry-on');
  });

  it('is empty when the bag is free', () => {
    expect(bagNote(0)).toBe('');
  });
});
