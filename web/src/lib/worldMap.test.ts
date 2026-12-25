import { describe, expect, it } from 'vitest';
import { fare } from '../test/fixtures';
import {
  dotRadius,
  fareDots,
  mapHeight,
  outlines,
  projectPlace,
  worldProjection,
  Z_LEGEND,
  zColor,
} from './worldMap';

const WIDTH = 800;
const HEIGHT = 400;
const projection = worldProjection(WIDTH, HEIGHT);

describe('mapHeight', () => {
  it('is half the width, in whole units', () => {
    expect(mapHeight(800)).toBe(400);
    expect(mapHeight(801)).toBe(401);
  });
});

describe('worldProjection', () => {
  it('centres the equator and prime meridian', () => {
    const [x, y] = projectPlace(projection, { lon: 0, lat: 0 });
    expect(x).toBeCloseTo(WIDTH / 2);
    expect(y).toBeCloseTo(HEIGHT / 2);
  });

  it('puts east to the right and north to the top', () => {
    const [tokyoX, tokyoY] = projectPlace(projection, { lon: 139.8, lat: 35.5 });
    const [limaX, limaY] = projectPlace(projection, { lon: -77.1, lat: -12 });
    expect(tokyoX).toBeGreaterThan(limaX);
    expect(tokyoY).toBeLessThan(limaY);
  });

  it('keeps the whole globe inside the frame', () => {
    const corners = [
      { lon: -180, lat: 0 },
      { lon: 180, lat: 0 },
      { lon: 0, lat: 90 },
      { lon: 0, lat: -90 },
    ];
    for (const corner of corners) {
      const [x, y] = projectPlace(projection, corner);
      expect(x).toBeGreaterThanOrEqual(0);
      expect(x).toBeLessThanOrEqual(WIDTH);
      expect(y).toBeGreaterThanOrEqual(-1e-9);
      expect(y).toBeLessThanOrEqual(HEIGHT + 1e-9);
    }
  });
});

describe('outlines', () => {
  it('draws the sphere, the graticule and the land', () => {
    const shapes = outlines(projection);
    expect(shapes.sphere).toMatch(/^M.*Z$/);
    expect(shapes.graticule).toMatch(/^M/);
    expect(shapes.land?.length).toBeGreaterThan(1000);
  });
});

describe('fareDots', () => {
  const seattle = fare({ destination: 'SEA', lat: 47.4, lon: -122.3, z: -0.5 });
  const tokyo = fare({ destination: 'NRT', lat: 35.8, lon: 140.4, z: -2.8 });
  const unscored = fare({ destination: 'LIM', lat: -12, lon: -77.1, z: null });
  const unplaced = fare({ destination: 'ZZZ', z: -4 });

  it('leaves out fares without coordinates', () => {
    const dots = fareDots([seattle, unplaced], projection);
    expect(dots.map((dot) => dot.fare.destination)).toEqual(['SEA']);
  });

  it('draws the lowest z last so the best deals stay on top', () => {
    const dots = fareDots([tokyo, seattle, unscored], projection);
    expect(dots.map((dot) => dot.fare.destination)).toEqual(['LIM', 'SEA', 'NRT']);
  });

  it('places each dot at its projected airport', () => {
    const [dot] = fareDots([tokyo], projection);
    const [x, y] = projectPlace(projection, { lon: 140.4, lat: 35.8 });
    expect([dot.x, dot.y]).toEqual([x, y]);
  });
});

describe('zColor', () => {
  it.each([
    [-2.5, 'var(--below-strong)'],
    [-2, 'var(--below)'],
    [-1.01, 'var(--below)'],
    [-1, 'var(--neutral)'],
    [null, 'var(--neutral)'],
    [0.99, 'var(--neutral)'],
    [1, 'var(--above)'],
    [1.99, 'var(--above)'],
    [2, 'var(--above-strong)'],
  ])('colours z of %s as %s', (z, color) => {
    expect(zColor(z)).toBe(color);
  });

  it('has a legend entry for every colour it uses', () => {
    const legendColors = Z_LEGEND.map((step) => step.color);
    const used = [-3, -1.5, 0, 1.5, 3].map(zColor);
    expect(legendColors).toEqual(used);
  });
});

describe('dotRadius', () => {
  it('enlarges deals', () => {
    expect(dotRadius(-2)).toBeGreaterThan(dotRadius(-1.99));
  });

  it('draws an unscored fare at the ordinary size', () => {
    expect(dotRadius(null)).toBe(dotRadius(0));
  });
});
