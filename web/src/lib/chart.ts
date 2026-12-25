import { distinctAscending } from './math';

export type Point = { x: number; y: number };
export type Series = { name: string; color: string; points: Point[] };
export type BandPoint = { x: number; low: number; high: number };
export type Bar = { label: string; value: number; emphasised: boolean; detail: string };
export type SeriesValue = { name: string; color: string; y: number };

export type Margin = { top: number; right: number; bottom: number; left: number };
export type Frame = { width: number; height: number; margin: Margin };
export type Domain = [low: number, high: number];
export type Scale = (value: number) => number;
export type Scales = { x: Scale; y: Scale };

const TICK_STEP_UNITS = [1, 2, 5];

export function niceTicks(low: number, high: number, count: number): number[] {
  const roughStep = (high - low || 1) / count;
  const magnitude = 10 ** Math.floor(Math.log10(roughStep));
  const candidates = TICK_STEP_UNITS.map((unit) => unit * magnitude);
  const step = candidates.find((candidate) => candidate >= roughStep) ?? 10 * magnitude;
  const ticks: number[] = [];
  for (let tick = Math.ceil(low / step) * step; tick <= high; tick += step) {
    ticks.push(tick);
  }
  return ticks;
}

export function spacedTicks(values: number[], count: number): number[] {
  const stride = Math.max(1, Math.ceil(values.length / count));
  return values.filter((_, position) => position % stride === 0);
}

export function labelStride(labelWidth: number, slot: number): number {
  return Math.max(1, Math.ceil(labelWidth / slot));
}

export function xValuesOf(series: Series[], band: BandPoint[]): number[] {
  const points = [...series.flatMap((line) => line.points), ...band];
  return distinctAscending(points.map((point) => point.x));
}

export function yValuesOf(series: Series[], band: BandPoint[]): number[] {
  const lineValues = series.flatMap((line) => line.points.map((point) => point.y));
  const bandValues = band.flatMap((point) => [point.low, point.high]);
  return [...lineValues, ...bandValues];
}

export function paddedDomain(values: number[], paddingShare: number): Domain {
  if (!values.length) return [0, 1];
  const low = Math.min(...values);
  const high = Math.max(...values);
  const padding = (high - low || high || 1) * paddingShare;
  return [Math.max(0, low - padding), high + padding];
}

function plotWidth(frame: Frame): number {
  return frame.width - frame.margin.left - frame.margin.right;
}

function plotHeight(frame: Frame): number {
  return frame.height - frame.margin.top - frame.margin.bottom;
}

export function slotWidth(slotCount: number, frame: Frame): number {
  return plotWidth(frame) / Math.max(slotCount, 1);
}

export function horizontalScale(values: number[], frame: Frame, reversed = false): Scale {
  const first = values.at(0) ?? 0;
  const last = values.at(-1) ?? 1;
  return (x) => {
    const share = last === first ? 0.5 : (x - first) / (last - first);
    return frame.margin.left + (reversed ? 1 - share : share) * plotWidth(frame);
  };
}

export function verticalScale([low, high]: Domain, frame: Frame): Scale {
  const baseline = frame.height - frame.margin.bottom;
  return (y) => {
    const share = (y - low) / (high - low || 1);
    return baseline - share * plotHeight(frame);
  };
}

export function linePath(points: Point[], scales: Scales): string {
  const vertices = points.map((point) => `${scales.x(point.x)},${scales.y(point.y)}`);
  return vertices.length ? `M${vertices.join('L')}` : '';
}

export function bandPath(band: BandPoint[], scales: Scales): string {
  const upper = band.map((point) => ({ x: point.x, y: point.high }));
  const lower = band.map((point) => ({ x: point.x, y: point.low })).reverse();
  const outline = linePath([...upper, ...lower], scales);
  return outline ? `${outline}Z` : '';
}

export function nearestValue(values: number[], scale: Scale, pixel: number): number | null {
  if (!values.length) return null;
  const distance = (value: number) => Math.abs(scale(value) - pixel);
  return values.reduce((best, value) => (distance(value) < distance(best) ? value : best));
}

export function valuesAt(series: Series[], x: number): SeriesValue[] {
  return series.flatMap((line) => {
    const point = line.points.find((candidate) => candidate.x === x);
    return point ? [{ name: line.name, color: line.color, y: point.y }] : [];
  });
}
