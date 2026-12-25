import { describe, expect, it } from 'vitest';
import { discount, zTone } from './scoring';

describe('discount', () => {
  it('is negative for a price below typical', () => {
    expect(discount({ price: 80, expected: 100 })).toBeCloseTo(-0.2);
  });

  it('is positive for a price above typical', () => {
    expect(discount({ price: 130, expected: 100 })).toBeCloseTo(0.3);
  });

  it('is zero at the typical price', () => {
    expect(discount({ price: 100, expected: 100 })).toBe(0);
  });

  it('is unknown without a typical price', () => {
    expect(discount({ price: 80, expected: null })).toBeNull();
  });

  it('is unknown for a typical price of zero', () => {
    expect(discount({ price: 80, expected: 0 })).toBeNull();
  });
});

describe('zTone', () => {
  it.each([
    [null, 'dim'],
    [-5, 'bad'],
    [-3.5, 'bad'],
    [-3.49, 'accent'],
    [-2, 'accent'],
    [-1.99, ''],
    [0, ''],
    [0.99, ''],
    [1, 'dim'],
    [4, 'dim'],
  ])('tones z of %s as "%s"', (z, tone) => {
    expect(zTone(z)).toBe(tone);
  });
});
