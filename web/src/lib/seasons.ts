const MONTHS_PER_YEAR = 12;
const CLEAR_CHANGE = 0.05;
const STRONG_CHANGE = 0.15;

export type SeasonTone = 'cheapest' | 'cheap' | 'usual' | 'dear' | 'dearest';

/** The twelve months as two digits, beginning with the one whose zero-based index is given. */
export function monthsFrom(firstIndex: number): string[] {
  return Array.from({ length: MONTHS_PER_YEAR }, (_, offset) => {
    const month = ((firstIndex + offset) % MONTHS_PER_YEAR) + 1;
    return String(month).padStart(2, '0');
  });
}

export function monthName(month: string): string {
  return new Date(2000, Number(month) - 1, 1).toLocaleDateString('en-US', { month: 'short' });
}

export function seasonTone(change: number): SeasonTone {
  if (change <= -STRONG_CHANGE) return 'cheapest';
  if (change <= -CLEAR_CHANGE) return 'cheap';
  if (change >= STRONG_CHANGE) return 'dearest';
  return change >= CLEAR_CHANGE ? 'dear' : 'usual';
}
