import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { live } from '../lib/live.svelte';
import { fakeApi, rejection, type Routes } from '../test/fakeApi';
import { fare, group } from '../test/fixtures';
import { alerts, enter, headersThatSort, pane, press, routes, textOf } from '../test/page';
import Search from './Search.svelte';

const T_NOW = Date.UTC(2027, 0, 1);
const FRONTIER = fare({ origin: 'SAN', price: 33, bag_fee: 120 });
const ALASKA = fare({ origin: 'LAX', price: 90 });
const FOUND = {
  total: 2,
  fares: [FRONTIER, ALASKA],
  one_way_pairs: [],
  open_jaws: [],
  progress: { queued: 0, finished: 0 },
};
const NOTHING = { ...FOUND, total: 0, fares: [] };
const SEARCH: Routes = {
  'GET groups': () => [group({ name: 'SoCal' })],
  'GET fares': () => FOUND,
};

async function renderSearch(query = '', served: Routes = {}) {
  const api = fakeApi({ ...SEARCH, ...served });
  render(Search, { query });
  await waitFor(() => {
    expect(textOf(pane('fares'))).not.toContain('Loading');
  });
  const lastQuery = () => api.sent('GET fares').at(-1)?.query;
  return { api, lastQuery };
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(T_NOW);
  location.hash = '#/search';
});

afterEach(async () => {
  await press(pane('search'), 'clear');
});

describe('Search', () => {
  it('starts with every round trip from home, cheapest first', async () => {
    const { lastQuery } = await renderSearch();
    expect(lastQuery()).toEqual({ trip: 'rt', per: 'date' });
    expect(routes(pane('fares'))).toEqual(['SAN > SEA', 'LAX > SEA']);
    expect(textOf(pane('fares'))).toContain('2 found');
  });

  it('answers a question about places, dates and nights', async () => {
    const { lastQuery } = await renderSearch();
    await enter(screen.getByLabelText('from'), 'SoCal');
    await enter(screen.getByLabelText('to'), 'Japan');
    await press(pane('search'), '3 months');
    await enter(screen.getByLabelText('fewest nights'), '7');
    await waitFor(() => {
      expect(lastQuery()).toEqual({
        origins: 'SoCal',
        destinations: 'Japan',
        trip: 'rt',
        depart_to: '2027-04-02',
        min_nights: '7',
        per: 'date',
      });
    });
    expect(location.hash).toContain('destinations=Japan');
  });

  it('takes its filters from the address', async () => {
    const { lastQuery } = await renderSearch('destinations=Japan&weekdays=fri%2C+sat');
    expect(lastQuery()).toMatchObject({ destinations: 'Japan', weekdays: 'fri, sat' });
    const friday = screen.getByRole('button', { name: 'fri' });
    expect(friday.getAttribute('aria-pressed')).toBe('true');
    await fireEvent.click(friday);
    await waitFor(() => {
      expect(lastQuery()).toMatchObject({ weekdays: 'sat' });
    });
  });

  it('remembers its filters after a visit to another view', async () => {
    const { lastQuery } = await renderSearch('destinations=Japan');
    await enter(screen.getByLabelText('price up to'), '800');
    render(Search, { query: '' });
    await waitFor(() => {
      expect(lastQuery()).toMatchObject({ destinations: 'Japan', max_price: '800' });
    });
    screen.getAllByRole('heading', { name: 'search' })[0].closest('.layout')?.remove();
  });

  it('lists each destination once on request', async () => {
    const { lastQuery } = await renderSearch();
    await press(pane('fares'), 'best per destination');
    await waitFor(() => {
      expect(lastQuery()).toMatchObject({ per: 'destination' });
    });
  });

  it('sorts by the price with a bag', async () => {
    await renderSearch();
    await press(pane('fares'), 'with bag');
    expect(routes(pane('fares'))).toEqual(['LAX > SEA', 'SAN > SEA']);
    expect(await headersThatSort(pane('fares'))).toContain('nights');
  });

  it('lists round trips on two one-way tickets', async () => {
    const pair = {
      way_out: fare({ origin: 'LAX', destination: 'SEA', depart_date: '2027-03-01', price: 90 }),
      way_back: fare({ origin: 'SEA', destination: 'SAN', depart_date: '2027-03-09', price: 70 }),
      nights: 8,
      price: 160,
      price_with_bags: 230,
      gap_km: 0,
    };
    await renderSearch('destinations=SEA', {
      'GET fares': () => ({ ...FOUND, one_way_pairs: [pair] }),
    });
    await press(pane('fares'), 'two one-ways from $160');
    const text = textOf(pane('fares'));
    expect(text).toContain('LAX > SEA');
    expect(text).toContain('SEA > SAN');
    expect(text).toContain('8 nights');
    expect(text).toContain('+$70 bags');
    await press(pane('fares'), 'cheapest per date');
    expect(routes(pane('fares'))).toEqual(['SAN > SEA', 'LAX > SEA']);
  });

  it('lists trips home from another city, with a search for the flight in between', async () => {
    const openJaw = {
      way_out: fare({ origin: 'LAX', destination: 'MAD', depart_date: '2027-03-01', price: 290 }),
      way_back: fare({ origin: 'BCN', destination: 'LAX', depart_date: '2027-03-15', price: 287 }),
      nights: 14,
      price: 577,
      price_with_bags: 577,
      gap_km: 483,
    };
    await renderSearch('destinations=Europe', {
      'GET fares': () => ({ ...FOUND, open_jaws: [openJaw] }),
    });
    await press(pane('fares'), 'back from another city from $577');
    expect(textOf(pane('fares'))).toContain('483 km');
    const between = within(pane('fares')).getByRole('link', { name: 'MAD > BCN' });
    expect(between.getAttribute('href')).toBe(
      '#/search/origins=MAD&destinations=BCN&trip=ow' +
        '&depart_from=2027-03-02&depart_to=2027-03-15&per=date',
    );
  });

  it('says when more fares fit than are listed', async () => {
    await renderSearch('', { 'GET fares': () => ({ ...FOUND, total: 3747 }) });
    expect(textOf(pane('fares'))).toContain('the 2 cheapest of 3,747');
  });

  it('says what to do when nothing fits', async () => {
    await renderSearch('', { 'GET fares': () => NOTHING });
    expect(textOf(pane('fares'))).toContain('No stored fare fits.');
  });

  it('names a place it does not know', async () => {
    const { api } = await renderSearch();
    api.serve('GET fares', rejection(400, 'unknown place: Atlantis'));
    await enter(screen.getByLabelText('to'), 'Atlantis');
    await screen.findByRole('alert');
    expect(alerts(pane('fares'))).toEqual(['could not load: unknown place: Atlantis']);
  });

  it('searches live and reads the fares again as the searches finish', async () => {
    const { api } = await renderSearch('destinations=Japan', {
      'POST fares/search': () => ({ queued: 12 }),
    });
    api.serve('GET fares', () => ({ ...FOUND, progress: { queued: 12, finished: 0 } }));
    await press(pane('search'), 'search live');
    await screen.findByText('12 live searches under way');
    expect(api.sent('POST fares/search')[0].body).toMatchObject({ destinations: 'Japan' });
    const reads = api.sent('GET fares').length;
    live.jobPulse += 1;
    await waitFor(() => {
      expect(api.sent('GET fares')).toHaveLength(reads + 1);
    });
  });

  it('says so when there is nothing left to search', async () => {
    await renderSearch('destinations=Japan', { 'POST fares/search': () => ({ queued: 0 }) });
    await press(pane('search'), 'search live');
    await screen.findByText('there is no date to search in this period');
  });

  it('searches live by itself when no stored fare fits', async () => {
    const { api } = await renderSearch('origins=EDI&destinations=LAX', {
      'GET fares': () => NOTHING,
      'POST fares/search': () => ({ queued: 30 }),
    });
    await waitFor(() => {
      expect(api.sent('POST fares/search')).toHaveLength(1);
    });
    expect(api.sent('POST fares/search')[0].body).toMatchObject({ origins: 'EDI' });
  });

  it('lists every flight of a single day and searches it live', async () => {
    const { api, lastQuery } = await renderSearch('origins=MAN&destinations=LAX&trip=ow', {
      'POST fares/search': () => ({ queued: 6 }),
    });
    expect(api.sent('POST fares/search')).toHaveLength(0);
    await enter(screen.getByLabelText('earliest departure'), '2026-12-31');
    await enter(screen.getByLabelText('latest departure'), '2026-12-31');
    await waitFor(() => {
      expect(lastQuery()).toMatchObject({ per: 'flight' });
      expect(api.sent('POST fares/search')).toHaveLength(1);
    });
    await enter(screen.getByLabelText('latest departure'), '2027-01-31');
    await waitFor(() => {
      expect(lastQuery()).toMatchObject({ per: 'date' });
    });
  });

  it('does not repeat a live search that found nothing', async () => {
    const { api } = await renderSearch('destinations=LAX', {
      'GET fares': () => ({ ...NOTHING, progress: { queued: 0, finished: 30 } }),
    });
    expect(textOf(pane('fares'))).toContain('Neither the stored fares nor a live search');
    expect(api.sent('POST fares/search')).toHaveLength(0);
  });

  it('says how long Google is paused', async () => {
    await renderSearch('destinations=LAX', {
      'GET fares': () => ({
        ...FOUND,
        progress: { queued: 40, finished: 0 },
        google_paused_until: T_NOW / 1000,
      }),
    });
    await screen.findByText(/40 searches left, Google is paused until \d+:\d\d [AP]M/);
  });

  it('needs a destination for a live search', async () => {
    await renderSearch();
    const button = within(pane('search')).getByRole('button', { name: 'search live' });
    expect(button.hasAttribute('disabled')).toBe(true);
  });
});
