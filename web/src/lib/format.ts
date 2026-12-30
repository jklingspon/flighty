import { SECONDS_PER_DAY } from './dates';
import { discount, type Priced } from './scoring';
import type { FlightDetails, TripKind } from './types';

const SECONDS_PER_MINUTE = 60;
const SECONDS_PER_HOUR = 3600;
const MINUTES_PER_HOUR = 60;
const MISSING = '-';

type Clock = Pick<FlightDetails, 't_depart' | 'zone'>;
type Departure = Clock & Pick<FlightDetails, 'flight_numbers'>;

const TRIP_KIND_NAMES: Record<TripKind, string> = { rt: 'round trip', ow: 'one way' };

const SOURCE_LABELS: Record<string, string> = {
  google: 'search',
  'google-explore': 'explore',
  skiplagged: 'skiplagged',
  kiwi: 'kiwi',
  travelpayouts: 'cached',
};

const CABIN_ABBREVIATIONS: Record<string, string> = {
  economy: 'econ',
  premium_economy: 'prem',
  business: 'biz',
  first: 'first',
};

function twoDigits(value: number): string {
  return String(value).padStart(2, '0');
}

export function usd(amount: number | null): string {
  if (amount === null) return MISSING;
  return '$' + Math.round(amount).toLocaleString('en-US');
}

export function percent(share: number): string {
  return `${Math.round(share * 100)}%`;
}

export function percentOrMissing(share: number | null): string {
  return share === null ? MISSING : percent(share);
}

export function percentBelow(fare: Priced): string {
  const share = discount(fare);
  if (share === null) return MISSING;
  const pointsBelow = Math.round(-share * 100);
  return pointsBelow >= 0 ? `-${pointsBelow}%` : `+${-pointsBelow}%`;
}

export function zScore(z: number | null): string {
  return z === null ? MISSING : z.toFixed(1);
}

export function age(t_past: number): string {
  if (t_past === 0) return MISSING;
  const elapsed = Math.max(0, Date.now() / 1000 - t_past);
  if (elapsed < SECONDS_PER_MINUTE) return `${Math.floor(elapsed)}s`;
  if (elapsed < SECONDS_PER_HOUR) return `${Math.floor(elapsed / SECONDS_PER_MINUTE)}m`;
  if (elapsed < SECONDS_PER_DAY) return `${Math.floor(elapsed / SECONDS_PER_HOUR)}h`;
  return `${Math.floor(elapsed / SECONDS_PER_DAY)}d`;
}

export function timeSpan(seconds: number): string {
  if (seconds < SECONDS_PER_HOUR) return `${Math.round(seconds / SECONDS_PER_MINUTE)}m`;
  if (seconds < SECONDS_PER_DAY) return `${Math.round(seconds / SECONDS_PER_HOUR)}h`;
  return `${Math.round(seconds / SECONDS_PER_DAY)}d`;
}

export function timeSpanOrMissing(seconds: number | null): string {
  return seconds === null ? MISSING : timeSpan(seconds);
}

export function shortDate(iso: string): string {
  const [year, month, day] = iso.split('-');
  return `${month}/${day}/${year.slice(2)}`;
}

export function monthDay(iso: string): string {
  const [, month, day] = iso.split('-');
  return `${month}/${day}`;
}

export function weekday(iso: string): string {
  return new Date(iso + 'T12:00:00').toLocaleDateString('en-US', { weekday: 'short' });
}

export function dayAndDate(iso: string): string {
  return `${weekday(iso)} ${shortDate(iso)}`;
}

export function dateRange(trip: { depart_date: string; return_date: string }): string {
  if (!trip.return_date) return dayAndDate(trip.depart_date);
  return `${dayAndDate(trip.depart_date)} to ${dayAndDate(trip.return_date)}`;
}

export function clockLabel(t_local: string): string {
  if (!t_local) return '';
  const [hour, minute] = t_local.split(':').map(Number);
  const half = hour < 12 ? 'am' : 'pm';
  return `${hour % 12 || 12}:${twoDigits(minute)}${half}`;
}

export function departureClock({ t_depart, zone }: Clock): string {
  return t_depart && [clockLabel(t_depart), zone].filter(Boolean).join(' ');
}

function flightDuration(minutes: number | null): string {
  if (!minutes) return '';
  return `${Math.floor(minutes / MINUTES_PER_HOUR)}h ${twoDigits(minutes % MINUTES_PER_HOUR)}m`;
}

export function clockAt(t_unix: number): string {
  return new Date(t_unix * 1000).toLocaleTimeString('en-US', {
    hour: 'numeric',
    minute: '2-digit',
    timeZoneName: 'short',
  });
}

export function stopsLabel(stops: number | null): string {
  if (stops === null) return MISSING;
  if (stops === 0) return 'nonstop';
  return stops === 1 ? '1 stop' : `${stops} stops`;
}

function layover(stop: string): string {
  const [airport, minutes] = stop.split(':');
  return minutes ? `${airport} ${flightDuration(Number(minutes))}` : airport;
}

export function layovers(via: string): string {
  return via.split(',').filter(Boolean).map(layover).join(', ');
}

export function departureSummary(flight: Departure): string {
  const leaves = flight.t_depart ? `leaves ${departureClock(flight)}` : '';
  return [flight.flight_numbers, leaves].filter(Boolean).join(', ');
}

export function flightSummary(flight: FlightDetails): string {
  const parts = [
    departureSummary(flight),
    flight.stops === null ? '' : stopsLabel(flight.stops),
    flightDuration(flight.duration_min),
    flight.via ? `via ${layovers(flight.via)}` : '',
  ];
  return parts.filter(Boolean).join(', ');
}

export function routeLabel(origin: string, destination: string): string {
  return `${origin} > ${destination}`;
}

export function sourceLabel(source: string): string {
  return SOURCE_LABELS[source] ?? source;
}

export function cabinLabel(cabin: string): string {
  return CABIN_ABBREVIATIONS[cabin] ?? cabin;
}

export function tripKindName(kind: TripKind): string {
  return TRIP_KIND_NAMES[kind];
}

export function tripLabel(nights: number | null): string {
  return nights ? `round trip, ${nights}n` : 'one way';
}

export function nightsLabel(nights: number | null): string {
  if (!nights) return 'one way';
  return nights === 1 ? '1 night' : `${nights} nights`;
}

export function bagNote(bagFee: number): string {
  return bagFee ? `+${usd(bagFee)} carry-on` : '';
}
