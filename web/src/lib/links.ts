import type { HiddenCityFare } from './types';

const SKIPLAGGED_FLIGHTS = 'https://skiplagged.com/flights';

export function skiplaggedLink(fare: HiddenCityFare): string {
  return [SKIPLAGGED_FLIGHTS, fare.origin, fare.hidden_destination, fare.depart_date].join('/');
}
