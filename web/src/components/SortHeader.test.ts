import { fireEvent, render, screen } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import { createSort, type Column, type Sort } from '../lib/sort.svelte';
import SortHeader from './SortHeader.svelte';
import SortHeaderRow from './SortHeaderRow.svelte';

type Row = { city: string; price: number };

const CITY: Column<Row> = { label: 'city', value: (row) => row.city };
const PRICE: Column<Row> = { label: 'price', value: (row) => row.price, numeric: true };

function headerRow(): HTMLTableRowElement {
  const table = document.createElement('table');
  document.body.append(table);
  return table.createTHead().insertRow();
}

function renderHeaders(sort: Sort<Row>): void {
  const row = headerRow();
  render(SortHeader<Row>, { target: row, props: { sort, columns: [CITY] } });
  render(SortHeader<Row>, { target: row, props: { sort, columns: [PRICE] } });
}

function header(label: string): HTMLElement {
  return screen.getByRole('columnheader', { name: new RegExp(`^${label}`) });
}

afterEach(() => {
  document.body.replaceChildren();
});

describe('SortHeader', () => {
  it('marks only the sorted column', () => {
    renderHeaders(createSort(CITY));
    expect(header('city').getAttribute('aria-sort')).toBe('ascending');
    expect(header('price').getAttribute('aria-sort')).toBe('none');
    expect(header('price').textContent).toBe('price');
    expect(header('city').textContent).not.toBe('city');
  });

  it('reverses the order when the sorted column is pressed', async () => {
    const sort = createSort(CITY);
    renderHeaders(sort);
    const ascendingText = header('city').textContent;
    await fireEvent.click(screen.getByRole('button', { name: /^city/ }));
    expect(header('city').getAttribute('aria-sort')).toBe('descending');
    expect(header('city').textContent).not.toBe(ascendingText);
    expect(sort.direction(CITY)).toBe('descending');
  });

  it('moves the sort to another column when that one is pressed', async () => {
    renderHeaders(createSort(CITY));
    await fireEvent.click(screen.getByRole('button', { name: 'price' }));
    expect(header('price').getAttribute('aria-sort')).toBe('ascending');
    expect(header('city').getAttribute('aria-sort')).toBe('none');
    expect(header('city').textContent).toBe('city');
  });

  it('right-aligns numeric columns only', () => {
    renderHeaders(createSort(CITY));
    expect(header('price').classList.contains('num')).toBe(true);
    expect(header('city').classList.contains('num')).toBe(false);
  });
});

describe('SortHeaderRow', () => {
  it('stacks the columns of a two-line cell in one header', async () => {
    const table = document.createElement('table');
    document.body.append(table);
    const props = { sort: createSort(CITY), columns: [[CITY, PRICE]] };
    render(SortHeaderRow<Row>, { target: table.createTHead(), props });
    const stacked = screen.getByRole('columnheader');
    expect(stacked.getAttribute('aria-sort')).toBe('ascending');
    await fireEvent.click(screen.getByRole('button', { name: 'price' }));
    await fireEvent.click(screen.getByRole('button', { name: /^price/ }));
    expect(stacked.getAttribute('aria-sort')).toBe('descending');
  });

  it('follows the sortable headers with blank ones for the action columns', () => {
    const table = document.createElement('table');
    document.body.append(table);
    const props = { sort: createSort(CITY), columns: [CITY, PRICE], actionColumns: 2 };
    render(SortHeaderRow<Row>, { target: table.createTHead(), props });
    const labels = screen.getAllByRole('columnheader').map((cell) => cell.textContent);
    expect(labels.slice(1)).toEqual(['price', '', '']);
    expect(labels).toHaveLength(4);
  });
});
