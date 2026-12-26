import { render, screen, within } from '@testing-library/svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { GroupBest } from '../../lib/types';
import { completeTrip, tripLeg } from '../../test/fixtures';
import BestNowPanel from './BestNowPanel.svelte';

const COLUMN = {
  group: 0,
  boughtAs: 1,
  flyOut: 2,
  flyBack: 3,
  length: 4,
  airline: 5,
  checked: 6,
  off: 7,
  total: 8,
};

function serve(groups: GroupBest[]): void {
  const answer = () => Promise.resolve(new Response(JSON.stringify(groups)));
  vi.stubGlobal('fetch', vi.fn<typeof fetch>(answer));
}

async function renderRows(groups: GroupBest[]): Promise<HTMLElement[]> {
  serve(groups);
  render(BestNowPanel);
  await screen.findByText(groups[0].group);
  return screen.getAllByRole('row').slice(1);
}

function cells(row: HTMLElement): string[] {
  const rowCells = within(row).getAllByRole('cell');
  return rowCells.map((cell) => cell.textContent.replace(/\s+/g, ' ').trim());
}

function links(row: HTMLElement): { text: string; href: string | null }[] {
  const anchors = within(row).getAllByRole('link');
  return anchors.map((anchor) => ({
    text: anchor.textContent.trim(),
    href: anchor.getAttribute('href'),
  }));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('BestNowPanel', () => {
  it('says so when no trip is scored yet', async () => {
    serve([]);
    render(BestNowPanel);
    expect(await screen.findByText('No scored live fares yet.')).toBeTruthy();
  });

  it('describes a round trip sold as one ticket', async () => {
    const [row] = await renderRows([{ group: 'Pacific Northwest', trips: [completeTrip()] }]);
    const texts = cells(row);
    expect(texts[COLUMN.group]).toBe('Pacific Northwest');
    expect(texts[COLUMN.boughtAs]).toBe('round trip');
    expect(texts[COLUMN.flyOut]).toBe('LAX > SEA Sat 03/07/26 8:30am AS 331');
    expect(texts[COLUMN.flyBack]).toBe('SEA > LAX Sat 03/14/26 5:05pm AS 331');
    expect(texts[COLUMN.length]).toBe('7n');
    expect(texts[COLUMN.total]).toBe('$200');
    expect(links(row)).toEqual([{ text: 'both flights', href: 'https://example.test/both' }]);
  });

  it('links each ticket with its price when the legs are bought apart', async () => {
    const apart = completeTrip({
      kind: 'two one-ways',
      out: tripLeg({ price: 120, link: 'https://example.test/out' }),
      back: tripLeg({ price: 95, link: 'https://example.test/back' }),
    });
    const [row] = await renderRows([{ group: 'Japan', trips: [apart] }]);
    expect(links(row)).toEqual([
      { text: 'out $120', href: 'https://example.test/out' },
      { text: 'back $95', href: 'https://example.test/back' },
    ]);
  });

  it('shows a trip that still lacks its return', async () => {
    const outboundOnly = completeTrip({
      back: null,
      nights: null,
      out: tripLeg({ price: 120 }),
    });
    const [row] = await renderRows([{ group: 'Japan', trips: [outboundOnly] }]);
    const texts = cells(row);
    expect(texts[COLUMN.boughtAs]).toBe('one way so far');
    expect(texts[COLUMN.flyBack]).toBe('searching');
    expect(texts[COLUMN.length]).toBe('');
    expect(links(row).map((link) => link.text)).toEqual(['out $120']);
  });

  it('prints how far the total is under typical, and nothing otherwise', async () => {
    const trips = [
      completeTrip({ kind: 'under', total: 200, typical: 250 }),
      completeTrip({ kind: 'level', total: 250, typical: 250 }),
      completeTrip({ kind: 'over', total: 300, typical: 250 }),
      completeTrip({ kind: 'unknown', total: 200, typical: null }),
    ];
    const rows = await renderRows([{ group: 'Japan', trips }]);
    expect(rows.map((row) => cells(row)[COLUMN.off])).toEqual(['-20%', '', '', '']);
  });

  it('counts the bags when it sets a trip against its typical price', async () => {
    const trips = [completeTrip({ total: 66, typical: 228, bag_fees: 120 })];
    const [row] = await renderRows([{ group: 'Pacific Northwest', trips }]);
    expect(cells(row)[COLUMN.off]).toBe('-18%');
  });

  it('shows how long ago the older of its prices was checked', async () => {
    const T_CHECKED = Date.now() / 1000 - 3 * 3600;
    const trips = [completeTrip({ seen_at: T_CHECKED })];
    const [row] = await renderRows([{ group: 'Japan', trips }]);
    expect(cells(row)[COLUMN.checked]).toBe('3h');
  });

  it('names the group on its first row only', async () => {
    const trips = [completeTrip({ kind: 'round trip' }), completeTrip({ kind: 'two one-ways' })];
    const rows = await renderRows([
      { group: 'Japan', trips },
      { group: 'Iceland', trips: [completeTrip()] },
    ]);
    expect(rows.map((row) => cells(row)[COLUMN.group])).toEqual(['Japan', '', 'Iceland']);
  });

  it('adds bag fees to the airline when there are any', async () => {
    const trips = [
      completeTrip({ kind: 'with bags', airlines: 'Spirit', bag_fees: 70 }),
      completeTrip({ kind: 'without', airlines: 'Alaska', bag_fees: 0 }),
    ];
    const rows = await renderRows([{ group: 'Japan', trips }]);
    expect(rows.map((row) => cells(row)[COLUMN.airline])).toEqual(['Spirit +$70 bags', 'Alaska']);
  });
});
