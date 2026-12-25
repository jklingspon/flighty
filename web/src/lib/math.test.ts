import { describe, expect, it } from 'vitest';
import { clamp, distinctAscending, shareOf } from './math';

describe('shareOf', () => {
  it('divides the part by the whole', () => {
    expect(shareOf(3, 4)).toBe(0.75);
  });

  it('reports no share of an empty whole', () => {
    expect(shareOf(0, 0)).toBe(0);
  });

  it('can exceed one when the part outgrows the whole', () => {
    expect(shareOf(150, 100)).toBe(1.5);
  });
});

describe('clamp', () => {
  it('keeps a value inside the limits', () => {
    expect(clamp(5, 2, 22)).toBe(5);
  });

  it('raises a value below the lower limit', () => {
    expect(clamp(-3, 2, 22)).toBe(2);
  });

  it('lowers a value above the upper limit', () => {
    expect(clamp(40, 2, 22)).toBe(22);
  });
});

describe('distinctAscending', () => {
  it('orders by size and drops repeats', () => {
    expect(distinctAscending([10, 2, -1, 2, 10])).toEqual([-1, 2, 10]);
  });

  it('leaves the input untouched', () => {
    const values = [3, 1, 2];
    distinctAscending(values);
    expect(values).toEqual([3, 1, 2]);
  });
});
