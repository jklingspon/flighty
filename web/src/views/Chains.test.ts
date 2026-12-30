import { fireEvent, render, screen, waitFor, within } from '@testing-library/svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { live } from '../lib/live.svelte';
import { fakeApi, rejection, unanswered, type Routes } from '../test/fakeApi';
import { chainLeg, chainSolution, group } from '../test/fixtures';
import { alerts, bodyRows, cellTexts, pane, press, textOf } from '../test/page';
import Chains from './Chains.svelte';

const T_NOW = 1_800_000_000;
const WINDOW = { start: '2027-03-01', end: '2027-03-29' };
const DEFAULT_STOPS = [
  { spec: 'SEA', min_nights: 2, max_nights: 4 },
  { spec: 'YVR', min_nights: 2, max_nights: 4 },
];

const VIA_SEATTLE_FIRST = {
  total: 310,
  bag_fees: 0,
  order: ['LAX', 'SEA', 'YVR', 'LAX'],
  legs: [
    chainLeg(),
    chainLeg({ origin: 'SEA', destination: 'YVR', date: '2026-06-04', price: 96 }),
    chainLeg({ origin: 'YVR', destination: 'LAX', date: '2026-06-08', price: 135 }),
  ],
};
const VIA_VANCOUVER_FIRST = {
  total: 342,
  bag_fees: 90,
  order: ['LAX', 'YVR', 'SEA', 'LAX'],
  legs: [chainLeg({ destination: 'YVR', price: 342 })],
};
const SOLVED = chainSolution({ itineraries: [VIA_SEATTLE_FIRST, VIA_VANCOUVER_FIRST] });

const CHAINS = { 'GET groups': () => [group()], 'POST chains/solve': () => SOLVED };

function builder(): HTMLElement {
  return pane('chain builder');
}

function homeField(): HTMLInputElement {
  return within(builder()).getByLabelText<HTMLInputElement>(/home/);
}

function stopFields(): HTMLInputElement[] {
  return within(builder()).getAllByLabelText<HTMLInputElement>('stop');
}

function statusText(): string {
  return textOf(within(builder()).getByRole('status'));
}

async function renderChains(routes: Routes = CHAINS) {
  const api = fakeApi(routes);
  render(Chains);
  await waitFor(() => {
    expect(homeField().value).not.toBe('');
  });
  return api;
}

async function type(field: HTMLElement, value: string): Promise<void> {
  await fireEvent.input(field, { target: { value } });
}

async function solve(): Promise<void> {
  await press(builder(), 'solve');
}

async function tickJobPulse(): Promise<void> {
  live.jobPulse += 1;
  await Promise.resolve();
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(T_NOW * 1000);
});

describe('Chains', () => {
  it('starts with two stops, a four-week window and a prompt to solve', () => {
    fakeApi({ 'GET groups': unanswered });
    render(Chains);
    expect(stopFields().map((field) => field.value)).toEqual(['SEA', 'YVR']);
    expect(within(builder()).getByLabelText<HTMLInputElement>(/earliest/).value).toBe(WINDOW.start);
    expect(within(builder()).getByLabelText<HTMLInputElement>(/latest/).value).toBe(WINDOW.end);
    expect(textOf(pane('itineraries'))).toContain('Set the stops and press solve.');
  });

  it('takes home from the first origin group that is switched on', async () => {
    const paused = group({ id: 1, spec: 'BUR', enabled: false });
    const active = group({ id: 2, spec: 'SAN, LAX' });
    await renderChains({ ...CHAINS, 'GET groups': () => [paused, active] });
    expect(homeField().value).toBe('SAN, LAX');
  });

  it('falls back to LAX when no origin group is switched on', async () => {
    await renderChains({ ...CHAINS, 'GET groups': () => [group({ role: 'destination' })] });
    expect(homeField().value).toBe('LAX');
  });

  it('leaves home blank and says why when the groups cannot be loaded', async () => {
    fakeApi({ 'GET groups': rejection(500, 'database is locked') });
    render(Chains);
    await screen.findByRole('alert');
    expect(alerts(builder())).toEqual(['could not load: database is locked']);
    expect(homeField().value).toBe('');
  });

  it('sends the plan and ranks the itineraries that come back', async () => {
    const api = await renderChains();
    await solve();
    await screen.findByText('$310');
    expect(api.sent('POST chains/solve').at(-1)?.body).toEqual({
      home: 'SAN, LAX',
      stops: DEFAULT_STOPS,
      ...WINDOW,
    });
    const itineraries = textOf(pane('itineraries'));
    expect(itineraries).toContain('fare coverage 5/6');
    expect(itineraries).toContain('#1 $310 LAX > SEA > YVR > LAX');
    expect(itineraries).toContain('#2 $342 +$90 carry-on LAX > YVR > SEA > LAX');
    expect(cellTexts(bodyRows(pane('itineraries'))[1])).toEqual([
      'SEA > YVR',
      'Thu 06/04/26',
      'Alaska',
      'AS 331, leaves 8:30am PST, nonstop, 2h 30m',
      '$96',
      'book',
    ]);
  });

  it('solves the first plan without being asked', async () => {
    const api = await renderChains();
    await screen.findByText('$310');
    expect(api.sent('POST chains/solve')).toHaveLength(1);
  });

  it('says so when the stored fares complete no itinerary', async () => {
    await renderChains({ ...CHAINS, 'POST chains/solve': () => chainSolution() });
    await solve();
    await screen.findByText(/No complete itinerary/);
    expect(textOf(pane('itineraries'))).toContain('fare coverage 5/6');
  });

  it('solves for the stops as edited, added and removed', async () => {
    const api = await renderChains();
    await press(builder(), 'add stop');
    await type(stopFields()[2], 'PDX');
    await fireEvent.click(within(builder()).getAllByRole('button', { name: 'remove' })[0]);
    expect(stopFields().map((field) => field.value)).toEqual(['YVR', 'PDX']);
    await type(within(builder()).getAllByLabelText('fewest nights')[0], '3');
    await type(within(builder()).getAllByLabelText('most nights')[0], '6');
    await solve();
    await screen.findByText('$310');
    expect(api.sent('POST chains/solve').at(-1)?.body).toMatchObject({
      stops: [
        { spec: 'YVR', min_nights: 3, max_nights: 6 },
        { spec: 'PDX', min_nights: 2, max_nights: 5 },
      ],
    });
  });

  it('solves from the home and within the window as edited', async () => {
    const api = await renderChains();
    await type(homeField(), 'BUR');
    await type(within(builder()).getByLabelText(/earliest/), '2027-05-01');
    await type(within(builder()).getByLabelText(/latest/), '2027-05-20');
    await solve();
    await screen.findByText('$310');
    expect(api.sent('POST chains/solve').at(-1)?.body).toMatchObject({
      home: 'BUR',
      start: '2027-05-01',
      end: '2027-05-20',
    });
  });

  it('shows why a plan was refused, and drops the reason once a plan solves', async () => {
    const api = await renderChains();
    api.serve('POST chains/solve', rejection(422, 'a chain needs at least one stop'));
    await solve();
    await screen.findByRole('alert');
    expect(alerts(builder())).toEqual(['a chain needs at least one stop']);
    api.serve('POST chains/solve', () => SOLVED);
    await solve();
    await waitFor(() => {
      expect(alerts()).toEqual([]);
    });
  });

  it('queues the missing legs, solves again and reports how many were queued', async () => {
    const api = await renderChains({ ...CHAINS, 'POST chains/scan': () => ({ queued: 14 }) });
    await press(builder(), 'scan missing legs');
    await screen.findByText('14 one-way searches queued');
    expect(api.sent('POST chains/solve')).toHaveLength(2);
    expect(api.sent('POST chains/scan')[0].body).toMatchObject({ stops: DEFAULT_STOPS });
  });

  it('reports a refused scan in place of the queued count', async () => {
    await renderChains({ ...CHAINS, 'POST chains/scan': rejection(422, 'window is in the past') });
    await press(builder(), 'scan missing legs');
    await screen.findByRole('alert');
    expect(alerts(builder())).toEqual(['window is in the past']);
    expect(statusText()).toBe('');
  });

  it('solves again on every finished search while searches are pending', async () => {
    const pending = chainSolution({ progress: { queued: 6 } });
    const api = await renderChains({ ...CHAINS, 'POST chains/solve': () => pending });
    await screen.findByText('6 searches pending');
    await tickJobPulse();
    await waitFor(() => {
      expect(api.sent('POST chains/solve')).toHaveLength(2);
    });
  });

  it('leaves a finished solution alone when a search finishes elsewhere', async () => {
    const api = await renderChains();
    await screen.findByText('$310');
    await tickJobPulse();
    await Promise.resolve();
    expect(api.sent('POST chains/solve')).toHaveLength(1);
  });
});
