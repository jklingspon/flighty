export function shareOf(part: number, whole: number): number {
  return part / Math.max(whole, 1);
}

export function clamp(value: number, low: number, high: number): number {
  return Math.max(low, Math.min(high, value));
}

export function distinctAscending(values: number[]): number[] {
  return [...new Set(values)].sort((first, second) => first - second);
}
