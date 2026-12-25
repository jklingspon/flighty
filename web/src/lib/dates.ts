export const SECONDS_PER_DAY = 86400;
const MS_PER_DAY = 1000 * SECONDS_PER_DAY;
const ISO_DATE_LENGTH = 10;

function isoDate(date: Date): string {
  return date.toISOString().slice(0, ISO_DATE_LENGTH);
}

export function isoDaysFromNow(days: number): string {
  return isoDate(new Date(Date.now() + days * MS_PER_DAY));
}

export function epochDaysOf(isoDay: string): number {
  return Date.parse(isoDay) / MS_PER_DAY;
}

export function secondsToDays(seconds: number): number {
  return seconds / SECONDS_PER_DAY;
}

export function isoDateOnDay(epochDays: number): string {
  return isoDate(new Date(epochDays * MS_PER_DAY));
}

export function nightsBetween(departDate: string, returnDate: string): number {
  return Math.round((Date.parse(returnDate) - Date.parse(departDate)) / MS_PER_DAY);
}
