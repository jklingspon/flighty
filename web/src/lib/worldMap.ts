import {
  geoGraticule10,
  geoNaturalEarth1,
  geoPath,
  type GeoProjection,
  type GeoSphere,
} from 'd3-geo';
import { feature } from 'topojson-client';
import world from 'world-atlas/land-110m.json';
import { DEAL_Z } from './scoring';
import type { RadarFare } from './types';

type Located = RadarFare & { lat: number; lon: number };
type Place = { lat: number; lon: number };
export type Dot = { fare: Located; x: number; y: number };
export type Outlines = { sphere: string | null; graticule: string | null; land: string | null };

const ASPECT = 0.5;
const DOT_RADIUS = 4;
const DEAL_DOT_RADIUS = 6;
const SPHERE: GeoSphere = { type: 'Sphere' };
const LAND = feature(world, world.objects.land);
const HIGHEST_Z_STEP = { color: 'var(--above-strong)', label: 'over 2' };
const LOWER_Z_STEPS = [
  { below: DEAL_Z, color: 'var(--below-strong)', label: 'z under -2' },
  { below: -1, color: 'var(--below)', label: '-2 to -1' },
  { below: 1, color: 'var(--neutral)', label: 'typical' },
  { below: 2, color: 'var(--above)', label: '1 to 2' },
];

export const Z_LEGEND = [...LOWER_Z_STEPS, HIGHEST_Z_STEP];

export function mapHeight(width: number): number {
  return Math.round(width * ASPECT);
}

export function worldProjection(width: number, height: number): GeoProjection {
  return geoNaturalEarth1().fitSize([width, height], SPHERE);
}

export function outlines(projection: GeoProjection): Outlines {
  const path = geoPath(projection);
  return { sphere: path(SPHERE), graticule: path(geoGraticule10()), land: path(LAND) };
}

export function projectPlace(projection: GeoProjection, place: Place): [number, number] {
  return projection([place.lon, place.lat]) ?? [0, 0];
}

function isLocated(fare: RadarFare): fare is Located {
  return fare.lat !== undefined && fare.lon !== undefined;
}

function highestZFirst(first: Dot, second: Dot): number {
  return (second.fare.z ?? 0) - (first.fare.z ?? 0);
}

export function fareDots(fares: RadarFare[], projection: GeoProjection): Dot[] {
  const dots = fares.filter(isLocated).map((fare) => {
    const [x, y] = projectPlace(projection, fare);
    return { fare, x, y };
  });
  return dots.sort(highestZFirst);
}

export function zColor(z: number | null): string {
  const step = LOWER_Z_STEPS.find((candidate) => (z ?? 0) < candidate.below);
  return (step ?? HIGHEST_Z_STEP).color;
}

export function dotRadius(z: number | null): number {
  return (z ?? 0) <= DEAL_Z ? DEAL_DOT_RADIUS : DOT_RADIUS;
}
