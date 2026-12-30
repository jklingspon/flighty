import { fireEvent, render, screen } from '@testing-library/svelte';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App.svelte';
import { fakeApi } from './test/fakeApi';
import { overview, recall, routeData, systemData } from './test/fixtures';
import { textOf } from './test/page';

const VIEW_LANDMARKS = [
  { key: '1', link: '1:feed', landmark: 'price collapses' },
  { key: '2', link: '2:search', landmark: 'search live' },
  { key: '3', link: '3:radar', landmark: 'destinations' },
  { key: '4', link: '4:route', landmark: /Enter two airport codes/ },
  { key: '5', link: '5:chains', landmark: 'chain builder' },
  { key: '6', link: '6:skiplag', landmark: 'risks' },
  { key: '7', link: '7:setup', landmark: 'trips to watch' },
  { key: '8', link: '8:system', landmark: 'recent requests' },
];

const EVERY_ROUTE = {
  'GET overview': () => overview(),
  'GET deals': () => [],
  'GET best-now': () => [],
  'GET collapses': () => ({ hits: [], cycle_age_s: null }),
  'GET hunts': () => [],
  'GET rules/matches': () => [],
  'GET tips': () => [],
  'GET hidden-city': () => ({ trips: [], one_ways: [] }),
  'GET groups': () => [],
  'GET radar': () => [],
  'GET fares': () => ({
    total: 0,
    fares: [],
    one_way_pairs: [],
    open_jaws: [],
    progress: { queued: 0, finished: 0 },
    google_paused_until: 0,
  }),
  'GET route': () => routeData(),
  'GET skiplag': () => [],
  'GET throwaways': () => [],
  'GET gateway-trips': () => [],
  'GET rules': () => [],
  'GET bookings': () => [],
  'GET settings': () => ({}),
  'GET system': () => systemData(),
  'GET recall': () => recall(),
};

class FakeEventSource {
  static opened: FakeEventSource[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  isClosed = false;

  constructor() {
    FakeEventSource.opened.push(this);
  }

  close(): void {
    this.isClosed = true;
  }
}

function currentLink(): string {
  const current = screen.getAllByRole('link').filter((link) => link.ariaCurrent === 'page');
  return current.map(textOf).join();
}

async function pressKey(key: string, modifiers: KeyboardEventInit = {}): Promise<void> {
  await fireEvent.keyDown(document.body, { key, ...modifiers });
}

function renderApp() {
  const api = fakeApi(EVERY_ROUTE);
  const view = render(App);
  return { api, unmount: view.unmount };
}

beforeEach(() => {
  FakeEventSource.opened = [];
  vi.stubGlobal('EventSource', FakeEventSource);
});

describe('App', () => {
  it('opens on the feed and numbers every view in the navigation', async () => {
    renderApp();
    await screen.findByText('price collapses');
    const links = screen.getAllByRole('link').map(textOf);
    expect(links.slice(0, VIEW_LANDMARKS.length)).toEqual(VIEW_LANDMARKS.map(({ link }) => link));
    expect(currentLink()).toBe('1:feed');
  });

  it.each(VIEW_LANDMARKS)('switches to $link when $key is pressed', async (view) => {
    location.hash = '#/chains';
    renderApp();
    await screen.findByText('chain builder');
    await pressKey(view.key);
    await screen.findByText(view.landmark);
    expect(currentLink()).toBe(view.link);
  });

  it('opens the view named in the address', async () => {
    location.hash = '#/skiplag';
    renderApp();
    await screen.findByText('risks');
    expect(currentLink()).toBe('6:skiplag');
  });

  it('loads the route named in the address, and again when the address names another', async () => {
    location.hash = '#/route/LAX/SEA';
    const { api } = renderApp();
    await screen.findByText('Los Angeles to Seattle, United States');
    location.hash = '#/route/SAN/JFK';
    await vi.waitFor(() => {
      expect(api.sent('GET route').map((call) => call.query)).toEqual([
        { origin: 'LAX', destination: 'SEA' },
        { origin: 'SAN', destination: 'JFK' },
      ]);
    });
    expect(screen.getByLabelText<HTMLInputElement>('origin airport').value).toBe('SAN');
  });

  it('leaves a digit typed into a field to the field', async () => {
    location.hash = '#/chains';
    renderApp();
    await screen.findByText('chain builder');
    await fireEvent.keyDown(screen.getByLabelText(/home/), { key: '1' });
    await fireEvent.keyDown(screen.getAllByLabelText('stop')[0], { key: '2' });
    await Promise.resolve();
    expect(location.hash).toBe('#/chains');
  });

  it('leaves browser shortcuts and other keys alone', async () => {
    renderApp();
    await screen.findByText('price collapses');
    await pressKey('5', { ctrlKey: true });
    await pressKey('5', { metaKey: true });
    await pressKey('5', { altKey: true });
    await pressKey('9');
    await pressKey('s');
    expect(location.hash).toBe('');
  });

  it('follows the live connection in the status bar and closes it on the way out', async () => {
    const { unmount } = renderApp();
    await screen.findByText('disconnected');
    const [source] = FakeEventSource.opened;
    source.onopen?.();
    await vi.waitFor(() => {
      expect(screen.queryByText('disconnected')).toBeNull();
    });
    unmount();
    expect(source.isClosed).toBe(true);
  });
});
