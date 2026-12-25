import { describe, expect, it } from 'vitest';
import { createSort, type Column } from './sort.svelte';

type Row = { city: string; price: number | null; airline?: string };

const CITY: Column<Row> = { label: 'city', value: (row) => row.city };
const PRICE: Column<Row> = { label: 'price', value: (row) => row.price, numeric: true };
const AIRLINE: Column<Row> = { label: 'airline', value: (row) => row.airline };

const ROWS: Row[] = [
  { city: 'Oslo', price: 300, airline: 'SAS' },
  { city: 'Lima', price: 20, airline: '' },
  { city: 'Rome', price: null, airline: 'ITA' },
  { city: 'Bali', price: 300 },
  { city: 'Doha', price: -5, airline: 'Qatar' },
  { city: 'Kiev', price: 0, airline: 'LOT' },
];

function cities(rows: Row[]): string[] {
  return rows.map((row) => row.city);
}

describe('createSort', () => {
  it('starts ascending on the initial column', () => {
    const sort = createSort(CITY);
    expect(cities(sort.apply(ROWS))).toEqual(['Bali', 'Doha', 'Kiev', 'Lima', 'Oslo', 'Rome']);
  });

  it('orders numbers by size, with negatives and zero before positives', () => {
    const sort = createSort(PRICE);
    expect(cities(sort.apply(ROWS))).toEqual(['Doha', 'Kiev', 'Lima', 'Oslo', 'Bali', 'Rome']);
  });

  it('reverses on a second toggle of the same column', () => {
    const sort = createSort(CITY);
    sort.toggle(CITY);
    expect(cities(sort.apply(ROWS))).toEqual(['Rome', 'Oslo', 'Lima', 'Kiev', 'Doha', 'Bali']);
  });

  it('returns to ascending on a third toggle', () => {
    const sort = createSort(CITY);
    sort.toggle(CITY);
    sort.toggle(CITY);
    expect(cities(sort.apply(ROWS))[0]).toBe('Bali');
  });

  it('starts ascending again when another column is chosen', () => {
    const sort = createSort(CITY);
    sort.toggle(CITY);
    sort.toggle(PRICE);
    expect(sort.direction(PRICE)).toBe('ascending');
    expect(cities(sort.apply(ROWS))[0]).toBe('Doha');
  });

  it('keeps rows with equal keys in their given order, in both directions', () => {
    const sort = createSort(PRICE);
    const ascending = cities(sort.apply(ROWS));
    sort.toggle(PRICE);
    const descending = cities(sort.apply(ROWS));
    expect(ascending.indexOf('Oslo')).toBeLessThan(ascending.indexOf('Bali'));
    expect(descending.indexOf('Oslo')).toBeLessThan(descending.indexOf('Bali'));
  });

  it('puts rows without a value last, in both directions', () => {
    const sort = createSort(PRICE);
    expect(cities(sort.apply(ROWS)).at(-1)).toBe('Rome');
    sort.toggle(PRICE);
    expect(cities(sort.apply(ROWS))).toEqual(['Oslo', 'Bali', 'Lima', 'Kiev', 'Doha', 'Rome']);
  });

  it('counts an empty string and an absent field as missing', () => {
    const sort = createSort(AIRLINE);
    expect(cities(sort.apply(ROWS))).toEqual(['Rome', 'Kiev', 'Doha', 'Oslo', 'Lima', 'Bali']);
  });

  it('leaves the given rows untouched', () => {
    const sort = createSort(PRICE);
    const before = cities(ROWS);
    sort.apply(ROWS);
    expect(cities(ROWS)).toEqual(before);
  });

  it('sorts nothing into nothing', () => {
    expect(createSort(PRICE).apply([])).toEqual([]);
  });

  it('reports a direction and marker for the sorted column only', () => {
    const sort = createSort(CITY);
    expect(sort.direction(CITY)).toBe('ascending');
    expect(sort.direction(PRICE)).toBe('none');
    expect(sort.marker(PRICE)).toBe('');
    const ascendingMarker = sort.marker(CITY);
    sort.toggle(CITY);
    expect(sort.direction(CITY)).toBe('descending');
    expect(sort.marker(CITY)).not.toBe(ascendingMarker);
    expect(sort.marker(CITY).trim()).toHaveLength(1);
  });
});
