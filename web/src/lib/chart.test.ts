import { describe, expect, it } from 'vitest';
import {
  bandPath,
  horizontalScale,
  labelStride,
  linePath,
  nearestValue,
  niceTicks,
  paddedDomain,
  slotWidth,
  spacedTicks,
  valuesAt,
  verticalScale,
  xValuesOf,
  yValuesOf,
  type BandPoint,
  type Frame,
  type Series,
} from './chart';

const FRAME: Frame = {
  width: 460,
  height: 190,
  margin: { top: 8, right: 14, bottom: 20, left: 46 },
};
const LEFT_EDGE = 46;
const RIGHT_EDGE = 446;
const TOP_EDGE = 8;
const BASELINE = 170;

const ROUND_TRIPS: Series = {
  name: 'round trip',
  color: 'teal',
  points: [
    { x: 3, y: 210 },
    { x: 1, y: 180 },
  ],
};
const ONE_WAYS: Series = { name: 'one way', color: 'amber', points: [{ x: 3, y: 95 }] };
const BAND: BandPoint[] = [
  { x: 0, low: 0, high: 100 },
  { x: 10, low: 0, high: 50 },
];

describe('niceTicks', () => {
  it('picks round steps inside the range', () => {
    expect(niceTicks(0, 100, 4)).toEqual([0, 50, 100]);
  });

  it('starts at the first round value above the lower end', () => {
    expect(niceTicks(87, 412, 4)).toEqual([100, 200, 300, 400]);
  });

  it('handles a range below one', () => {
    expect(niceTicks(0, 1, 3)).toEqual([0, 0.5, 1]);
  });

  it('gives a flat range its single value', () => {
    expect(niceTicks(5, 5, 4)).toEqual([5]);
  });
});

describe('spacedTicks', () => {
  it('thins values to about the wanted count', () => {
    const values = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13];
    expect(spacedTicks(values, 6)).toEqual([1, 4, 7, 10, 13]);
  });

  it('keeps every value when there are few', () => {
    expect(spacedTicks([4, 8], 6)).toEqual([4, 8]);
  });

  it('has no ticks without values', () => {
    expect(spacedTicks([], 6)).toEqual([]);
  });
});

describe('labelStride', () => {
  it('skips slots until a label fits', () => {
    expect(labelStride(36, 10)).toBe(4);
  });

  it('labels every slot that is wide enough', () => {
    expect(labelStride(36, 120)).toBe(1);
  });
});

describe('chart values', () => {
  it('collects each x once, in ascending order, from lines and band', () => {
    expect(xValuesOf([ROUND_TRIPS, ONE_WAYS], BAND)).toEqual([0, 1, 3, 10]);
  });

  it('collects line values and both band edges', () => {
    expect(yValuesOf([ROUND_TRIPS, ONE_WAYS], BAND)).toEqual([210, 180, 95, 0, 100, 0, 50]);
  });

  it('reads each series at an x and skips series without a point there', () => {
    expect(valuesAt([ROUND_TRIPS, ONE_WAYS], 1)).toEqual([
      { name: 'round trip', color: 'teal', y: 180 },
    ]);
    expect(valuesAt([ROUND_TRIPS, ONE_WAYS], 3)).toHaveLength(2);
    expect(valuesAt([ROUND_TRIPS, ONE_WAYS], 2)).toEqual([]);
  });
});

describe('paddedDomain', () => {
  it('pads both ends by a share of the spread', () => {
    expect(paddedDomain([100, 200], 0.08)).toEqual([92, 208]);
  });

  it('never drops below zero', () => {
    expect(paddedDomain([1, 101], 0.08)).toEqual([0, 109]);
  });

  it('pads a single value by a share of itself', () => {
    expect(paddedDomain([50], 0.08)).toEqual([46, 54]);
  });

  it('opens a small range above a lone zero', () => {
    expect(paddedDomain([0], 0.08)).toEqual([0, 0.08]);
  });

  it('falls back to the unit range without values', () => {
    expect(paddedDomain([], 0.08)).toEqual([0, 1]);
  });
});

describe('horizontalScale', () => {
  it('spans the plot from first to last value', () => {
    const scale = horizontalScale([0, 5, 10], FRAME);
    expect(scale(0)).toBe(LEFT_EDGE);
    expect(scale(5)).toBe((LEFT_EDGE + RIGHT_EDGE) / 2);
    expect(scale(10)).toBe(RIGHT_EDGE);
  });

  it('runs right to left when reversed', () => {
    const scale = horizontalScale([0, 5, 10], FRAME, true);
    expect(scale(0)).toBe(RIGHT_EDGE);
    expect(scale(10)).toBe(LEFT_EDGE);
  });

  it('centres a single value', () => {
    expect(horizontalScale([7], FRAME)(7)).toBe((LEFT_EDGE + RIGHT_EDGE) / 2);
  });

  it('maps the unit range when there are no values', () => {
    const scale = horizontalScale([], FRAME);
    expect(scale(0)).toBe(LEFT_EDGE);
    expect(scale(1)).toBe(RIGHT_EDGE);
  });
});

describe('verticalScale', () => {
  it('puts the low end on the baseline and the high end at the top', () => {
    const scale = verticalScale([0, 100], FRAME);
    expect(scale(0)).toBe(BASELINE);
    expect(scale(50)).toBe((BASELINE + TOP_EDGE) / 2);
    expect(scale(100)).toBe(TOP_EDGE);
  });

  it('keeps a flat domain on the baseline', () => {
    expect(verticalScale([5, 5], FRAME)(5)).toBe(BASELINE);
  });
});

describe('paths', () => {
  const scales = {
    x: horizontalScale([0, 10], FRAME),
    y: verticalScale([0, 100], FRAME),
  };

  it('draws a line through the points in the order given', () => {
    const points = [
      { x: 0, y: 0 },
      { x: 5, y: 100 },
      { x: 10, y: 0 },
    ];
    expect(linePath(points, scales)).toBe('M46,170L246,8L446,170');
  });

  it('draws a lone point as a move with no segment', () => {
    expect(linePath([{ x: 10, y: 100 }], scales)).toBe('M446,8');
  });

  it('draws nothing without points', () => {
    expect(linePath([], scales)).toBe('');
    expect(bandPath([], scales)).toBe('');
  });

  it('closes a band along its upper edge and back along its lower edge', () => {
    expect(bandPath(BAND, scales)).toBe('M46,8L446,89L446,170L46,170Z');
  });
});

describe('nearestValue', () => {
  const scale = horizontalScale([0, 5, 10], FRAME);

  it('finds the value drawn closest to a pixel', () => {
    expect(nearestValue([0, 5, 10], scale, 250)).toBe(5);
    expect(nearestValue([0, 5, 10], scale, 9999)).toBe(10);
    expect(nearestValue([0, 5, 10], scale, -40)).toBe(0);
  });

  it('prefers the earlier value on a tie', () => {
    expect(nearestValue([0, 5, 10], scale, 146)).toBe(0);
  });

  it('follows a reversed scale', () => {
    const reversed = horizontalScale([0, 5, 10], FRAME, true);
    expect(nearestValue([0, 5, 10], reversed, 440)).toBe(0);
  });

  it('finds nothing among no values', () => {
    expect(nearestValue([], scale, 250)).toBeNull();
  });
});

describe('slotWidth', () => {
  it('shares the plot width between the slots', () => {
    expect(slotWidth(4, FRAME)).toBe(100);
  });

  it('gives the whole plot to an empty chart', () => {
    expect(slotWidth(0, FRAME)).toBe(400);
  });
});
