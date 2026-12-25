import { nightsBetween } from './dates';
import type { Fare } from './types';

export type Cell = { fare: Fare; nights: number };
export type PriceRange = { low: number; high: number };

export function toCells(fares: Fare[]): Cell[] {
  return fares.map((fare) => ({ fare, nights: nightsBetween(fare.depart_date, fare.return_date) }));
}

export function priceRange(fares: Fare[]): PriceRange {
  const prices = fares.map((fare) => fare.price);
  return { low: Math.min(...prices), high: Math.max(...prices) };
}

export function cheapness(price: number, range: PriceRange): number {
  const logLow = Math.log(range.low);
  const logHigh = Math.log(range.high);
  if (logHigh === logLow) return 1;
  return 1 - (Math.log(price) - logLow) / (logHigh - logLow);
}

export function rampColor(price: number, range: PriceRange, ramp: string[]): string {
  const step = Math.floor(cheapness(price, range) * ramp.length);
  return ramp[Math.min(ramp.length - 1, step)];
}
