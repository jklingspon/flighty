import { fireEvent, render, screen, within } from '@testing-library/svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fakeApi, rejection, unanswered, type Routes } from '../test/fakeApi';
import { fare, oneWayFare, routeData, timing, trackedFlight } from '../test/fixtures';
import {
  alerts,
  bodyRows,
  cellTexts,
  column,
  headersThatSort,
  pane,
  press,
  textOf,
} from '../test/page';
import RouteView from './RouteView.svelte';

const T_FIRST_POINT = Date.UTC(2026, 0, 1) / 1000;
const CHART_WIDTH = 600;
const CHART_LEFT_EDGE = 46;
const DAY = 86400;
const LAX_SEA = { origin: 'LAX', destination: 'SEA' };
const PROMPT = 'Enter two airport codes, or pick a route from the feed or radar.';
const DATES_COLUMN = 0;
const PRICE_COLUMN = 1;
const SEEN_COLUMN = 4;
const CHANGE_COLUMN = 9;

const WEEK_LONG = fare();
const FOUR_NIGHTS_STALE = fare({
  depart_date: '2026-03-08',
  return_date: '2026-03-12',
  nights: 4,
  price: 210,
  z: 0.3,
  state: 'stale',
});
const ONE_WAY = oneWayFare({ depart_date: '2026-03-09' });

const BUSY_ROUTE = routeData({
  stats: {
    rt: { n: 420, min_price: 150, expected: 240, google_range: [180, 320] },
    ow: { n: 90, min_price: 70, expected: 120, google_range: null },
  },
  round_trips: [WEEK_LONG, FOUR_NIGHTS_STALE],
  one_ways: [ONE_WAY],
  flights: [
    trackedFlight({ id: 1, first_price: 220, last_price: 180 }),
    trackedFlight({ id: 2, first_price: 180, last_price: 200 }),
    trackedFlight({ id: 3, first_price: 180, last_price: 180 }),
  ],
  lengths: [
    {
      nights: 4,
      price: 210,
      depart_date: '2026-03-08',
      return_date: '2026-03-12',
      well_priced: false,
    },
    {
      nights: 7,
      price: 180,
      depart_date: '2026-03-07',
      return_date: '2026-03-14',
      well_priced: true,
    },
  ],
  history: [
    { day: '2026-01-01', kind: 'rt', low: 200 },
    { day: '2026-01-02', kind: 'rt', low: 190 },
    { day: '2026-01-01', kind: 'ow', low: 100 },
  ],
  trip_history: {
    fare: WEEK_LONG,
    points: [
      { at: T_FIRST_POINT, price: 200 },
      { at: T_FIRST_POINT + DAY, price: 180 },
    ],
  },
  timing: { rt: timing() },
  sweep: { queued: 3 },
});

function chart(label: string): HTMLElement {
  return screen.getByRole('img', { name: label });
}

function marks(label: string, shape: string): Element[] {
  return [...chart(label).querySelectorAll(shape)];
}

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(CHART_WIDTH);
});

async function renderRoute(routes: Routes = {}) {
  const api = fakeApi({ 'GET route': () => BUSY_ROUTE, ...routes });
  render(RouteView, LAX_SEA);
  await screen.findByText('Los Angeles to Seattle, United States');
  return api;
}

describe('RouteView', () => {
  it('asks for two airports and sends nothing when the route is incomplete', () => {
    const api = fakeApi({});
    render(RouteView, { origin: 'LAX', destination: '' });
    expect(screen.getByText(PROMPT)).toBeTruthy();
    expect(api.calls).toEqual([]);
  });

  it('keeps the prompt and the typed codes while the route is loading', () => {
    fakeApi({ 'GET route': unanswered });
    render(RouteView, LAX_SEA);
    expect(screen.getByText(PROMPT)).toBeTruthy();
    expect(screen.getByLabelText<HTMLInputElement>('origin airport').value).toBe('LAX');
    expect(screen.getByLabelText<HTMLInputElement>('destination airport').value).toBe('SEA');
  });

  it('says why a route could not be loaded', async () => {
    fakeApi({ 'GET route': rejection(404, 'no airport has the code SEX') });
    render(RouteView, { origin: 'LAX', destination: 'SEX' });
    await screen.findByRole('alert');
    expect(alerts()).toEqual(['could not load: no airport has the code SEX']);
    expect(screen.getByText(PROMPT)).toBeTruthy();
  });

  it('heads a loaded route with its cities, distance and pending searches', async () => {
    const api = await renderRoute();
    expect(api.sent('GET route')[0].query).toEqual(LAX_SEA);
    expect(screen.getByText('1,540 km')).toBeTruthy();
    expect(screen.getByText('3 searches pending')).toBeTruthy();
  });

  it('summarises each trip kind and the well-priced lengths', async () => {
    await renderRoute();
    const [roundTrip, oneWay] = bodyRows(pane('usual prices'));
    expect(cellTexts(roundTrip)).toEqual(['round trip', '$150', '$240', '$180 to $320', '420']);
    expect(cellTexts(oneWay)).toEqual(['one way', '$70', '$120', '', '90']);
    expect(textOf(pane('usual prices'))).toContain('Stays within 5% of the best price 7 nights');
  });

  it('says in each pane of an unobserved route what is missing', async () => {
    await renderRoute({ 'GET route': () => routeData() });
    expect(textOf(pane('round trips by departure and length'))).toContain('0 current fares');
    expect(screen.getByText(/Use sweep dates to fill this grid/)).toBeTruthy();
    expect(screen.getByText('No round-trip fares stored.')).toBeTruthy();
    expect(screen.getByText('No observations yet.')).toBeTruthy();
    expect(screen.getByText('No one-way fares stored.')).toBeTruthy();
    expect(screen.getByText(/No timing estimate yet/)).toBeTruthy();
    expect(screen.getByText(/No flights logged yet/)).toBeTruthy();
    expect(bodyRows(pane('cheapest current fares'))).toEqual([]);
  });

  it('gives the booking verdict with its backtest and the cheapest window', async () => {
    await renderRoute();
    const booking = textOf(pane('booking window'));
    expect(booking).toContain('buy 12% of 40 similar fares fell 10% within 14 days');
    expect(booking).toContain('cheapest between 45 and 21 days before departure');
    expect(chart('typical price by days before departure')).toBeTruthy();
  });

  it('gives no verdict without a backtest and names a single cheapest week', async () => {
    const { points } = timing().curve;
    const unmeasured = timing({
      signal: null,
      curve: { points, best_window: { from_lead_days: 25, to_lead_days: 25 } },
    });
    await renderRoute({ 'GET route': () => routeData({ timing: { rt: unmeasured } }) });
    const booking = textOf(pane('booking window'));
    expect(booking).toContain('too few similar fares to say whether to wait');
    expect(booking).toContain('cheapest about 25 days before departure');
  });

  it('lists the cheapest fares of both kinds by price and marks a stale one', async () => {
    await renderRoute();
    const fares = pane('cheapest current fares');
    expect(column(fares, PRICE_COLUMN)).toEqual(['$90', '$180', '$210']);
    expect(column(fares, DATES_COLUMN)).toEqual([
      'Mon 03/09/26 one way',
      'Sat 03/07/26 to Sat 03/14/26 7 nights',
      'Sun 03/08/26 to Thu 03/12/26 4 nights',
    ]);
    expect(column(fares, SEEN_COLUMN)).toEqual(['- search', '- search', '- stale']);
  });

  it('sorts the current fares by the header that is pressed', async () => {
    await renderRoute();
    const fares = pane('cheapest current fares');
    await press(fares, /^dates/);
    expect(column(fares, PRICE_COLUMN)).toEqual(['$180', '$210', '$90']);
  });

  it('sorts the current fares by any of their columns', async () => {
    await renderRoute();
    expect(await headersThatSort(pane('cheapest current fares'))).toEqual([
      'dates',
      'nights',
      'price',
      'z',
      'airline',
      'flight time',
      'seen',
    ]);
  });

  it('says how the price of each tracked flight has moved', async () => {
    await renderRoute();
    expect(column(pane('tracked flights'), CHANGE_COLUMN)).toEqual(['down $40', 'up $20', 'same']);
  });

  it('names the lines of the price history', async () => {
    await renderRoute();
    const history = textOf(pane('price history'));
    expect(history).toContain('round trip');
    expect(history).toContain('one way');
    expect(history).toContain('03/07/26 return trip, per Google');
  });

  it('describes the round trip under the pointer in the grid', async () => {
    await renderRoute();
    const cells = marks('price by departure and trip length', 'rect');
    expect(cells).toHaveLength(2);
    await fireEvent.pointerEnter(cells[0]);
    const grid = pane('round trips by departure and length');
    expect(textOf(grid)).toContain('$180 7 nights');
    expect(textOf(grid)).toContain('Sat 03/07/26 to Sat 03/14/26');
    await fireEvent.pointerLeave(cells[0]);
    expect(textOf(grid)).not.toContain('7 nights');
  });

  it('describes the bar under the pointer in both bar charts', async () => {
    await renderRoute();
    const [fourNights] = marks('cheapest price by trip length in nights', 'rect');
    await fireEvent.pointerEnter(fourNights);
    expect(textOf(pane('cheapest price by trip length'))).toContain('03/08/26 to 03/12/26');
    const [oneWay] = marks('one-way fare by departure date', 'rect');
    await fireEvent.pointerEnter(oneWay);
    expect(textOf(pane('one-way fares by departure'))).toContain('Mon Alaska nonstop');
    await fireEvent.pointerLeave(oneWay);
    expect(textOf(pane('one-way fares by departure'))).not.toContain('Mon Alaska nonstop');
  });

  it('reads the price history at the day under the pointer', async () => {
    await renderRoute();
    const history = pane('price history');
    await fireEvent.pointerMove(chart('lowest price by day'), { clientX: CHART_LEFT_EDGE });
    expect(within(history).getByText('round trip $200')).toBeTruthy();
    expect(within(history).getByText('one way $100')).toBeTruthy();
    await fireEvent.pointerLeave(chart('lowest price by day'));
    expect(within(history).queryByText('round trip $200')).toBeNull();
  });

  it('opens the route typed into the form, in capitals', async () => {
    await renderRoute();
    await fireEvent.input(screen.getByLabelText('origin airport'), { target: { value: ' sfo' } });
    await fireEvent.input(screen.getByLabelText('destination airport'), {
      target: { value: 'jfk ' },
    });
    await press(document.body, 'open');
    expect(location.hash).toBe('#/route/SFO/JFK');
  });

  it('queues a sweep of the dates, says how many searches and loads the route again', async () => {
    const api = await renderRoute({ 'POST route/sweep': () => ({ queued: 12 }) });
    await press(document.body, 'sweep dates');
    await screen.findByText('12 searches queued');
    expect(api.sent('POST route/sweep')[0].body).toEqual(LAX_SEA);
    expect(api.sent('GET route')).toHaveLength(2);
  });

  it('says why a sweep was refused', async () => {
    await renderRoute({
      'POST route/sweep': rejection(422, 'origin and destination are the same'),
    });
    await press(document.body, 'sweep dates');
    await screen.findByRole('alert');
    expect(alerts()).toEqual(['origin and destination are the same']);
    expect(textOf(screen.getByRole('status'))).toBe('');
  });

  it('queues a live check of one fare and confirms it', async () => {
    const api = await renderRoute({ 'POST fare/check': () => ({ queued: 1 }) });
    const [cheapest] = bodyRows(pane('cheapest current fares'));
    await press(cheapest, 'check');
    await screen.findByText('live check queued');
    expect(api.sent('POST fare/check')[0].body).toEqual(ONE_WAY);
  });

  it('says in the pane of the fares why a live check was refused', async () => {
    await renderRoute({ 'POST fare/check': rejection(422, 'depart_date is in the past') });
    const fares = pane('cheapest current fares');
    const [cheapest] = bodyRows(fares);
    await press(cheapest, 'check');
    await screen.findByRole('alert');
    expect(alerts(fares)).toEqual(['depart_date is in the past']);
    expect(alerts()).toHaveLength(1);
    expect(textOf(screen.getByRole('status'))).toBe('');
    expect(cellTexts(cheapest)[PRICE_COLUMN]).toBe('$90');
  });
});
