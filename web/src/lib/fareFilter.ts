import { nightsBetween } from './dates';
import type { Fare, TripKind } from './types';

export type FareFilter = {
  origins: string;
  destinations: string;
  trip: 'any' | TripKind;
  depart_from: string;
  depart_to: string;
  min_nights: number | null;
  max_nights: number | null;
  max_price: number | null;
  max_stops: number | null;
  max_hours: number | null;
  weekdays: string;
  per: 'date' | 'destination' | 'flight';
};

export const NO_FILTER: FareFilter = {
  origins: '',
  destinations: '',
  trip: 'rt',
  depart_from: '',
  depart_to: '',
  min_nights: null,
  max_nights: null,
  max_price: null,
  max_stops: null,
  max_hours: null,
  weekdays: '',
  per: 'flight',
};
export const WEEKDAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
const DAYS_LISTED_IN_FULL = 7;
const NUMERIC_FIELDS = ['min_nights', 'max_nights', 'max_price', 'max_stops', 'max_hours'];

export function filledIn(filter: FareFilter): Record<string, string | number> {
  const fields = Object.entries(filter).filter(([, value]) => value !== null && value !== '');
  return Object.fromEntries(fields) as Record<string, string | number>;
}

export function toQuery(filter: FareFilter): string {
  const fields = Object.entries(filledIn(filter));
  return new URLSearchParams(fields.map(([field, value]) => [field, String(value)])).toString();
}

export function fromQuery(query: string): FareFilter {
  const known = [...new URLSearchParams(query)].filter(([field]) => field in NO_FILTER);
  const typed = known.map(([field, text]) => [
    field,
    NUMERIC_FIELDS.includes(field) ? Number(text) : text,
  ]);
  return { ...NO_FILTER, ...Object.fromEntries(typed) } as FareFilter;
}

export function toggleWeekday(weekdays: string, day: string): string {
  const chosen = WEEKDAYS.filter((name) => weekdays.includes(name) !== (name === day));
  return chosen.join(', ');
}

export function isListedInFull({ depart_from, depart_to }: FareFilter): boolean {
  const daysAfterFirst = nightsBetween(depart_from, depart_to);
  return daysAfterFirst >= 0 && daysAfterFirst < DAYS_LISTED_IN_FULL;
}

export function fareId(fare: Fare): string {
  const { origin, destination, depart_date, return_date, flight_numbers } = fare;
  return [origin, destination, depart_date, return_date, flight_numbers].join('/');
}
