import { fireEvent, render, screen, within } from '@testing-library/svelte';
import { describe, expect, it } from 'vitest';
import { fakeApi, rejection, unanswered, type Call, type Routes } from '../test/fakeApi';
import { fare, group } from '../test/fixtures';
import {
  alerts,
  bodyRows,
  cellTexts,
  headersThatSort,
  pane,
  press,
  routes,
  textOf,
} from '../test/page';
import Radar from './Radar.svelte';

const TOKYO = fare({
  destination: 'NRT',
  city: 'Tokyo',
  country: 'Japan',
  continent: 'AS',
  lat: 35.76,
  lon: 140.39,
  price: 480,
  expected: 800,
  z: -2.6,
});
const LISBON = fare({
  destination: 'LIS',
  city: 'Lisbon',
  country: 'Portugal',
  continent: 'EU',
  lat: 38.77,
  lon: -9.13,
  price: 610,
  expected: 700,
  z: -1.1,
});
const SEATTLE_ABOVE_TYPICAL = fare({
  destination: 'SEA',
  city: 'Seattle',
  country: 'United States',
  continent: 'NA',
  lat: 47.45,
  lon: -122.31,
  price: 250,
  expected: 240,
  z: 0.2,
});
const HONOLULU_ONE_WAY = fare({
  destination: 'HNL',
  city: 'Honolulu',
  country: 'United States',
  continent: 'OC',
  return_date: '',
  nights: null,
  price: 99,
  expected: 180,
  z: -2.2,
});
const DENVER_FROM_SAN = fare({
  origin: 'SAN',
  destination: 'DEN',
  city: 'Denver',
  country: 'United States',
  continent: 'NA',
  price: 80,
  expected: 150,
  z: -1.9,
});

function faresFor(call: Call) {
  if (call.query.kind === 'ow') return [HONOLULU_ONE_WAY];
  if (call.query.origins === 'SAN') return [DENVER_FROM_SAN];
  return [TOKYO, LISBON, SEATTLE_ABOVE_TYPICAL];
}

const JAPAN_SEASON = {
  group: 'Japan',
  months: [
    { month: '01', change: -0.21, trips: 40 },
    { month: '07', change: 0.32, trips: 25 },
    { month: '10', change: null, trips: 3 },
  ],
};

const RADAR: Routes = {
  'GET groups': () => [group()],
  'GET radar': faresFor,
  'GET seasons': () => [JAPAN_SEASON],
};

async function renderRadar(routes: Routes = RADAR) {
  const api = fakeApi(routes);
  render(Radar);
  await screen.findByRole('button', { name: 'SAN' });
  await screen.findByText('Tokyo');
  return { api, destinations: pane('destinations'), map: pane('map') };
}

describe('Radar', () => {
  it('frames both panes and offers the trip kinds before any answer arrives', () => {
    fakeApi({ 'GET groups': unanswered, 'GET radar': unanswered, 'GET seasons': unanswered });
    render(Radar);
    expect(textOf(pane('destinations'))).toContain('0 priced');
    const kinds = within(pane('map')).getByRole('group', { name: 'trip kind' });
    expect(within(kinds).getAllByRole('button').map(textOf)).toEqual(['round trip', 'one way']);
    expect(alerts()).toEqual([]);
  });

  it('lists the fares below typical from the strongest signal down', async () => {
    const { destinations } = await renderRadar();
    expect(routes(destinations)).toEqual(['LAX > NRT', 'LAX > LIS']);
    expect(textOf(destinations)).toContain('2 priced');
  });

  it('explains an empty list', async () => {
    fakeApi({ ...RADAR, 'GET radar': () => [SEATTLE_ABOVE_TYPICAL] });
    render(Radar);
    await screen.findByRole('button', { name: 'SAN' });
    expect(textOf(pane('destinations'))).toContain('No fare below its typical price here yet.');
  });

  it('adds the fares at or above typical when every fare is chosen', async () => {
    const { destinations } = await renderRadar();
    await press(destinations, 'every fare');
    expect(routes(destinations)).toEqual(['LAX > NRT', 'LAX > LIS', 'LAX > SEA']);
  });

  it('narrows the list to one continent and widens it again', async () => {
    const { destinations } = await renderRadar();
    const continents = within(destinations).getByRole('group', { name: 'continent' });
    await press(continents, 'EU');
    expect(routes(destinations)).toEqual(['LAX > LIS']);
    await press(continents, 'all');
    expect(routes(destinations)).toHaveLength(2);
  });

  it('asks for the fares of the origins that are switched on', async () => {
    const { map, destinations } = await renderRadar();
    const origins = within(map).getByRole('group', { name: 'origins' });
    await press(origins, 'SAN');
    await screen.findByText(/Denver/);
    expect(routes(destinations)).toEqual(['SAN > DEN']);
    expect(within(origins).getByRole('button', { pressed: true }).textContent.trim()).toBe('SAN');
    await press(origins, 'SAN');
    await screen.findByText('Tokyo');
    expect(within(origins).queryByRole('button', { pressed: true })).toBeNull();
  });

  it('asks for one-way fares when that trip kind is chosen', async () => {
    const { map, destinations } = await renderRadar();
    await press(map, 'one way');
    await screen.findByText(/Honolulu/);
    expect(routes(destinations)).toEqual(['LAX > HNL']);
  });

  it('sorts the list by the header that is pressed', async () => {
    const { destinations } = await renderRadar();
    await press(destinations, /^city/);
    expect(routes(destinations)).toEqual(['LAX > LIS', 'LAX > NRT']);
    await press(destinations, /^city/);
    expect(routes(destinations)).toEqual(['LAX > NRT', 'LAX > LIS']);
  });

  it('sorts by any of its columns', async () => {
    const { destinations } = await renderRadar();
    expect(await headersThatSort(destinations)).toEqual([
      'route',
      'city',
      'price',
      'with bag',
      'typical',
      'off',
      'z',
      'dates',
      'nights',
      'airline',
      'flight time',
      'seen',
    ]);
  });

  it('draws one linked dot per listed fare and describes the one under the pointer', async () => {
    const { map } = await renderRadar();
    const tokyo = within(map).getByRole('link', { name: 'LAX > NRT' });
    expect(within(map).getAllByRole('link')).toHaveLength(2);
    expect(tokyo.getAttribute('href')).toBe('#/route/LAX/NRT');
    await fireEvent.pointerEnter(tokyo);
    expect(textOf(map)).toContain('LAX to NRT Tokyo, Japan');
    expect(textOf(map)).toContain('$480 typical $800 -40%');
    await fireEvent.pointerLeave(tokyo);
    expect(textOf(map)).not.toContain('LAX to NRT');
  });

  it('shows how dear each month is for a group and leaves thin months blank', async () => {
    const { api, map } = await renderRadar();
    await screen.findByText('Japan', { selector: 'th' });
    const [japan] = bodyRows(pane('cheap months')).slice(-1);
    expect(cellTexts(japan).filter(Boolean).sort()).toEqual(['+32', '-21']);
    await press(map, 'one way');
    await screen.findByText(/Honolulu/);
    expect(api.sent('GET seasons').at(-1)?.query).toEqual({ kind: 'ow' });
  });

  it('opens the route of a row that is clicked', async () => {
    const { destinations } = await renderRadar();
    await fireEvent.click(within(bodyRows(destinations)[0]).getByText('$480'));
    expect(location.hash).toBe('#/route/LAX/NRT');
  });

  it('queues a live check of a fare and stays on the radar', async () => {
    const { api, destinations } = await renderRadar({
      ...RADAR,
      'POST fare/check': () => ({ queued: 1 }),
    });
    await press(bodyRows(destinations)[0], 'check');
    expect(api.sent('POST fare/check')[0].body).toEqual(TOKYO);
    expect(location.hash).toBe('');
    expect(alerts()).toEqual([]);
  });

  it('shows in the destinations pane why a live check was refused', async () => {
    const { destinations, map } = await renderRadar({
      ...RADAR,
      'POST fare/check': rejection(422, 'depart_date is in the past'),
    });
    await press(bodyRows(destinations)[0], 'check');
    await screen.findByRole('alert');
    expect(alerts(destinations)).toEqual(['depart_date is in the past']);
    expect(alerts(map)).toEqual([]);
    expect(routes(destinations)).toEqual(['LAX > NRT', 'LAX > LIS']);
  });

  it('reports failed fares in the destinations pane and failed origins in the map pane', async () => {
    fakeApi({
      ...RADAR,
      'GET groups': rejection(500, 'database is locked'),
      'GET radar': rejection(503, 'fare store is rebuilding'),
    });
    render(Radar);
    await screen.findAllByRole('alert');
    expect(alerts(pane('destinations'))).toEqual(['could not load: fare store is rebuilding']);
    expect(alerts(pane('map'))).toEqual(['could not load: database is locked']);
  });
});
