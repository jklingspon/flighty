import { fireEvent, render } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Deal } from '../../lib/types';
import { deal } from '../../test/fixtures';
import DealRow from './DealRow.svelte';

const T_NOW = 1_800_000_000;
const HOUR = 3600;
const DAY = 86400;
const COLUMN = { price: 1, typical: 2, off: 3, flight: 5, state: 6 };

function renderRow(shown: Deal): HTMLTableRowElement {
  const table = document.createElement('table');
  document.body.append(table);
  const body = table.createTBody();
  render(DealRow, { target: body, props: { deal: shown } });
  return body.rows[0];
}

function cellText(row: HTMLTableRowElement, column: number): string {
  return row.cells[column].textContent.replace(/\s+/g, ' ').trim();
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(T_NOW * 1000);
  location.hash = '';
});

afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
});

describe('DealRow', () => {
  it('sets the price against the typical price', () => {
    const row = renderRow(deal({ price: 480, expected: 800, z: -2.6 }));
    expect(cellText(row, COLUMN.price)).toBe('$480');
    expect(cellText(row, COLUMN.typical)).toBe('$800');
    expect(cellText(row, COLUMN.off)).toBe('-40% -2.6');
    expect(row.cells[COLUMN.off].querySelector('.accent')?.textContent).toBe('-2.6');
  });

  it('tags a mistake fare and leaves an ordinary deal without a tag', () => {
    const mistake = renderRow(deal({ tier: 'mistake' }));
    const ordinary = renderRow(deal({ tier: 'deal' }));
    expect(mistake.querySelector('.tag')?.textContent).toBe('mistake');
    expect(ordinary.querySelector('.tag')).toBeNull();
  });

  it('adds the carry-on fee below the price when there is one', () => {
    expect(cellText(renderRow(deal({ price: 480, bag_fee: 70 })), COLUMN.price)).toBe(
      '$480 +$70 bag',
    );
  });

  it('calls a candidate unverified', () => {
    const row = renderRow(deal({ state: 'candidate' }));
    expect(cellText(row, COLUMN.state)).toContain('unverified');
    expect(row.cells[COLUMN.state].querySelector('.notice')).toBeTruthy();
  });

  it('calls a verified deal live', () => {
    const row = renderRow(deal({ state: 'live' }));
    expect(cellText(row, COLUMN.state)).toContain('live');
    expect(row.classList.contains('expired')).toBe(false);
  });

  it('says what an expired deal rose to and how long it lasted', () => {
    const t_created = T_NOW - 3 * HOUR;
    const expired = deal({
      state: 'expired',
      created_at: t_created,
      expired_at: t_created + 2 * HOUR,
      expired_price: 910,
      expiry_reason: 'price rose',
    });
    const row = renderRow(expired);
    expect(cellText(row, COLUMN.state)).toContain('rose to $910, lasted 2h');
    expect(row.classList.contains('expired')).toBe(true);
  });

  it('gives the recorded reason when an expired deal has no later price', () => {
    const expired = deal({
      state: 'expired',
      created_at: T_NOW - 3 * DAY,
      expired_at: T_NOW - DAY,
      expiry_reason: 'sold out',
    });
    expect(cellText(renderRow(expired), COLUMN.state)).toContain('sold out, lasted 2d');
  });

  it('calls an expired deal gone when nothing more is known', () => {
    const expired = deal({ state: 'expired', created_at: T_NOW - DAY });
    expect(cellText(renderRow(expired), COLUMN.state)).toContain('gone, lasted 0m');
  });

  it('ages a deal from its expiry, else its verification, else its creation', () => {
    const times = {
      created_at: T_NOW - 5 * HOUR,
      verified_at: T_NOW - 2 * HOUR,
      expired_at: T_NOW - HOUR,
    };
    const expired = renderRow(deal(times));
    const verified = renderRow(deal({ ...times, expired_at: null }));
    const created = renderRow(deal({ ...times, expired_at: null, verified_at: null }));
    expect(cellText(expired, COLUMN.state)).toContain('checked 1h ago');
    expect(cellText(verified, COLUMN.state)).toContain('checked 2h ago');
    expect(cellText(created, COLUMN.state)).toContain('checked 5h ago');
  });

  it('links to a cheaper nearby airport when there is one', () => {
    const nearby = { origin: 'SAN', price: 420, link: 'https://example.test/san' };
    const row = renderRow(deal({ cheaper_nearby: nearby }));
    const link = row.cells[COLUMN.typical].querySelector('a');
    expect(cellText(row, COLUMN.typical)).toContain('SAN $420');
    expect(link?.getAttribute('href')).toBe('https://example.test/san');
    expect(renderRow(deal()).cells[COLUMN.typical].querySelector('a')).toBeNull();
  });

  it('opens the route when the row is clicked', async () => {
    const row = renderRow(deal({ origin: 'LAX', destination: 'NRT' }));
    await fireEvent.click(row.cells[COLUMN.price]);
    expect(location.hash).toBe('#/route/LAX/NRT');
  });

  it('leaves a click on the booking link to the link', async () => {
    const row = renderRow(deal());
    const booking = row.querySelector('a[target="_blank"]');
    if (!booking) throw new Error('the row has no booking link');
    booking.addEventListener('click', (event) => event.preventDefault());
    await fireEvent.click(booking);
    expect(location.hash).toBe('');
  });
});
