import { render, screen, within } from '@testing-library/svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { live } from '../lib/live.svelte';
import {
  fakeApi,
  rejection,
  unanswered,
  type Call,
  type Reply,
  type Routes,
} from '../test/fakeApi';
import {
  collapse,
  completeTrip,
  deal,
  hiddenCityFare,
  hiddenCityTrip,
  hunt,
  huntCell,
  splitPart,
  tip,
  watchedTrip,
} from '../test/fixtures';
import { alerts, column, headersThatSort, pane, press, textOf } from '../test/page';
import Feed from './Feed.svelte';

const T_NOW = 1_800_000_000;
const HOUR = 3600;
const PANES = [
  'deals',
  'best now by group',
  'price collapses',
  'watched trips',
  'published deals',
  'hidden-city',
];
const ROUTE_COLUMN = 1;
const PRICE_COLUMN = 4;

const EMPTY_FEED = {
  'GET deals': () => [],
  'GET best-now': () => [],
  'GET collapses': () => ({ hits: [], cycle_age_s: null }),
  'GET hunts': () => [],
  'GET rules/matches': () => [],
  'GET tips': () => [],
  'GET hidden-city': () => ({ trips: [], one_ways: [] }),
};

function everyRoute(reply: Reply): Routes {
  const routes = Object.keys(EMPTY_FEED).map((route): [string, Reply] => [route, reply]);
  return Object.fromEntries(routes);
}

async function tickDealPulse(): Promise<void> {
  live.dealPulse += 1;
  await Promise.resolve();
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(T_NOW * 1000);
});

describe('Feed', () => {
  it('frames every pane before any answer arrives', () => {
    fakeApi(everyRoute(unanswered));
    render(Feed);
    const titles = screen.getAllByRole('heading').map(textOf);
    expect(titles).toEqual(PANES);
    expect(textOf(pane('price collapses'))).toContain('first world sweep still running');
    expect(alerts()).toEqual([]);
  });

  it('says in each pane that it has nothing to show', async () => {
    fakeApi(EMPTY_FEED);
    render(Feed);
    await screen.findByText(/No feed items yet/);
    expect(textOf(pane('deals'))).toContain('0 shown');
    expect(textOf(pane('deals'))).toContain('No deals in this view yet.');
    expect(textOf(pane('best now by group'))).toContain('No scored live fares yet.');
    expect(textOf(pane('price collapses'))).toContain('None in the last 7 days.');
    expect(textOf(pane('watched trips'))).toContain('No matches yet.');
    expect(textOf(pane('hidden-city'))).toContain('No hidden-city fare saves $50 and 30%');
  });

  it('reports the failure in the pane whose request failed', async () => {
    fakeApi({ ...EMPTY_FEED, 'GET tips': rejection(502, 'feed reader is down') });
    render(Feed);
    await screen.findByRole('alert');
    expect(alerts(pane('published deals'))).toEqual(['could not load: feed reader is down']);
    expect(alerts()).toHaveLength(1);
  });

  it('reports a failure once in a pane fed by two requests', async () => {
    fakeApi(everyRoute(rejection(500, 'database is locked')));
    render(Feed);
    await screen.findAllByRole('alert');
    expect(alerts(pane('watched trips'))).toEqual(['could not load: database is locked']);
    expect(alerts()).toHaveLength(PANES.length);
  });

  it('keeps the deals of the last good answer when a refresh fails, then recovers', async () => {
    const api = fakeApi({ ...EMPTY_FEED, 'GET deals': () => [deal()] });
    render(Feed);
    await screen.findByText('Tokyo');
    api.serve('GET deals', rejection(500, 'database is locked'));
    await tickDealPulse();
    await screen.findByRole('alert');
    expect(column(pane('deals'), ROUTE_COLUMN)).toEqual(['LAX > NRT']);
    api.serve('GET deals', () => [deal({ destination: 'KIX', city: 'Osaka' })]);
    await tickDealPulse();
    await screen.findByText('Osaka');
    expect(alerts()).toEqual([]);
  });
});

describe('deals pane', () => {
  const DEALS = [
    deal({ id: 1, destination: 'NRT', kind: 'rt', price: 480, z: -2.6 }),
    deal({ id: 2, destination: 'HNL', kind: 'ow', price: 120, z: -3.1, nights: null }),
    deal({ id: 3, destination: 'LIS', kind: 'rt', price: 610, z: -2.1 }),
  ];
  const MISSED = [deal({ id: 9, destination: 'CDG', state: 'expired', expired_at: T_NOW - HOUR })];

  function dealsInState(call: Call) {
    return call.query.state === 'expired' ? MISSED : DEALS;
  }

  async function renderDeals(): Promise<HTMLElement> {
    fakeApi({ ...EMPTY_FEED, 'GET deals': dealsInState });
    render(Feed);
    await screen.findByText('LAX > HNL');
    return pane('deals');
  }

  it('lists the active deals from the strongest signal down and counts them', async () => {
    const deals = await renderDeals();
    expect(column(deals, ROUTE_COLUMN)).toEqual(['LAX > HNL', 'LAX > NRT', 'LAX > LIS']);
    expect(textOf(deals)).toContain('3 shown');
  });

  it('asks the server for missed deals when that state is chosen', async () => {
    const deals = await renderDeals();
    await press(within(deals).getByRole('group', { name: 'deal state' }), 'missed');
    await screen.findByText('LAX > CDG');
    expect(column(deals, ROUTE_COLUMN)).toEqual(['LAX > CDG']);
    expect(textOf(deals)).toContain('1 shown');
  });

  it('narrows the list to one kind of trip', async () => {
    const deals = await renderDeals();
    const kinds = within(deals).getByRole('group', { name: 'trip kind' });
    await press(kinds, 'one way');
    expect(column(deals, ROUTE_COLUMN)).toEqual(['LAX > HNL']);
    await press(kinds, 'round trip');
    expect(column(deals, ROUTE_COLUMN)).toEqual(['LAX > NRT', 'LAX > LIS']);
    await press(kinds, 'all trips');
    expect(column(deals, ROUTE_COLUMN)).toHaveLength(DEALS.length);
  });

  it('leaves out deals outside your travel dates, except mistake fares, until asked', async () => {
    const otherDates = { is_travel_time: false };
    const dealsAnyTime = [
      deal({ id: 1, destination: 'NRT', z: -2.6 }),
      deal({ id: 2, destination: 'HNL', z: -3.1, ...otherDates }),
      deal({ id: 3, destination: 'LIS', z: -4.1, tier: 'mistake', ...otherDates }),
    ];
    fakeApi({ ...EMPTY_FEED, 'GET deals': () => dealsAnyTime });
    render(Feed);
    await screen.findByText('LAX > NRT');
    const deals = pane('deals');
    expect(column(deals, ROUTE_COLUMN)).toEqual(['LAX > LIS', 'LAX > NRT']);
    await press(within(deals).getByRole('group', { name: 'travel dates' }), 'all dates');
    expect(column(deals, ROUTE_COLUMN)).toHaveLength(dealsAnyTime.length);
  });

  it('sorts by a column when its header is pressed, and reverses on the second press', async () => {
    const deals = await renderDeals();
    await press(deals, /^price/);
    expect(column(deals, PRICE_COLUMN)).toEqual(['$120', '$480', '$610']);
    await press(deals, /^price/);
    expect(column(deals, PRICE_COLUMN)).toEqual(['$610', '$480', '$120']);
    const header = within(deals).getByRole('columnheader', { name: /^price/ });
    expect(header.getAttribute('aria-sort')).toBe('descending');
  });

  it('sorts by any of its columns', async () => {
    const deals = await renderDeals();
    expect(await headersThatSort(deals)).toEqual([
      'tier',
      'route',
      'destination',
      'trip',
      'price',
      'cheaper',
      'typical',
      'off',
      'z',
      'dates',
      'airline',
      'cabin',
      'outbound flight',
      'state',
      'checked',
    ]);
  });
});

describe('side panes', () => {
  it('describes a price collapse with its confirmation and the sweep age', async () => {
    const hits = [
      collapse({ id: 1, at: T_NOW - 2 * HOUR }),
      collapse({
        id: 2,
        destination: 'FCO',
        city: 'Rome',
        confirmed_one_way: 950,
        confirmed_round_trip: 1800,
      }),
      collapse({ id: 3, destination: 'MAD', city: 'Madrid', checked_at: T_NOW }),
    ];
    fakeApi({ ...EMPTY_FEED, 'GET collapses': () => ({ hits, cycle_age_s: 6 * HOUR }) });
    render(Feed);
    await screen.findByText(/Lisbon/);
    const collapses = textOf(pane('price collapses'));
    expect(collapses).toContain('your destinations last swept within 6h');
    expect(collapses).toContain(
      '$900 LAX > LIS Lisbon biz, Sat 05/02/26 half its usual sweep price or less ($2,400), live search pending, 2h ago',
    );
    expect(collapses).toContain('live one way $950, live round trip $1,800');
    expect(collapses).toContain('live search found no fare');
  });

  it('lists the cheapest dates and split tickets of a watch rule, then its matches', async () => {
    const split = {
      plan: 'HNL',
      total: 560,
      through_price: 640,
      saving: 80,
      parts: [
        splitPart(),
        splitPart({
          origin: 'HNL',
          destination: 'NRT',
          price: 360,
          part_depart: '2026-03-08',
          t_depart: '',
          flight_numbers: '',
        }),
      ],
    };
    fakeApi({
      ...EMPTY_FEED,
      'GET hunts': () => [hunt({ cheapest: [huntCell()], splits: [split] })],
      'GET rules/matches': () => [watchedTrip()],
    });
    render(Feed);
    await screen.findByText('Japan in spring');
    const watched = textOf(pane('watched trips'));
    expect(watched).toContain('42 date pairs searched, ceiling $700');
    expect(watched).toContain('$640 LAX > NRT Sat 03/07/26 to Sat 03/14/26 NH 105, leaves 11:15am');
    expect(watched).toContain(
      '$560 as separate tickets via HNL, $80 under the through fare of $640',
    );
    expect(watched).toContain(
      'LAX > HNL $200 Sat 03/07/26 (HA 3, leaves 9:00am), then HNL > NRT $360 Sun 03/08/26.',
    );
    expect(watched).toContain('round trip, 7n, econ, Alaska');
    expect(watched).not.toContain('No matches yet.');
  });

  it('names only the airline of a hidden-city return whose flight is unknown', async () => {
    const trip = hiddenCityTrip({ back_t_depart: '', back_flight_numbers: '' });
    fakeApi({ ...EMPTY_FEED, 'GET hidden-city': () => ({ trips: [trip], one_ways: [] }) });
    render(Feed);
    await screen.findAllByText(/Denver/);
    expect(textOf(pane('hidden-city'))).toContain('Back $81 DEN > LAX on Frontier.');
  });

  it('marks mistake fares and mutes published deals that name none of your places', async () => {
    const tips = [
      tip({ id: 1, title: 'Tokyo from $480', matched: 'LAX', mistake: 1 }),
      tip({ id: 2, title: 'Boston to Dublin from $300', link: 'https://example.test/dublin' }),
    ];
    fakeApi({ ...EMPTY_FEED, 'GET tips': () => tips });
    render(Feed);
    const yours = await screen.findByRole('link', { name: 'Tokyo from $480' });
    const elsewhere = screen.getByRole('link', { name: 'Boston to Dublin from $300' });
    expect(yours.classList.contains('muted')).toBe(false);
    expect(elsewhere.classList.contains('muted')).toBe(true);
    expect(elsewhere.getAttribute('href')).toBe('https://example.test/dublin');
    expect(within(pane('published deals')).getAllByText('mistake')).toHaveLength(1);
  });

  it('prices a hidden-city round trip and a one-way with links to the listing', async () => {
    const board = { trips: [hiddenCityTrip()], one_ways: [hiddenCityFare({ id: 2, price: 95 })] };
    fakeApi({ ...EMPTY_FEED, 'GET hidden-city': () => board });
    render(Feed);
    await screen.findAllByText(/Denver/);
    const hiddenCity = pane('hidden-city');
    expect(textOf(hiddenCity)).toContain('$170 LAX > DEN Denver and back');
    expect(textOf(hiddenCity)).toContain('$120 under the $290 round trip.');
    expect(textOf(hiddenCity)).toContain('Back $81 DEN > LAX on Frontier, F9 501, leaves 6:40pm.');
    expect(textOf(hiddenCity)).toContain('$95 LAX > DEN Denver one way, Fri 04/10/26');
    const listings = within(hiddenCity).getAllByRole('link');
    expect(listings[0].getAttribute('href')).toBe(
      'https://skiplagged.com/flights/LAX/DEN/2026-04-10',
    );
  });

  it('shows the best trip of each group', async () => {
    fakeApi({ ...EMPTY_FEED, 'GET best-now': () => [{ group: 'Japan', trips: [completeTrip()] }] });
    render(Feed);
    await screen.findByText('Japan');
    expect(column(pane('best now by group'), 0)).toEqual(['Japan']);
  });
});
