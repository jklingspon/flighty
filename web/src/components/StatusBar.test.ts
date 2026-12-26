import { render, screen } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { live } from '../lib/live.svelte';
import { fakeApi, rejection, unreachable } from '../test/fakeApi';
import { overview } from '../test/fixtures';
import { alerts, textOf } from '../test/page';
import StatusBar from './StatusBar.svelte';

const REFRESH_MS = 15000;

function bar(): string {
  return textOf(screen.getByRole('contentinfo'));
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
});

afterEach(() => {
  live.connected = false;
});

describe('StatusBar', () => {
  it('counts deals, fares and requests against the daily budget', async () => {
    fakeApi({ 'GET overview': () => overview() });
    render(StatusBar);
    await screen.findByText('3 live');
    expect(bar()).toContain('mistake 0 unverified 2 fares 12,840 on 1,310 routes hidden-city 17');
    expect(bar()).toContain('queued 9 requests 120/400');
    expect(bar()).toContain('scanning');
  });

  it('raises the tone of live deals and mistake fares only when there are some', async () => {
    fakeApi({ 'GET overview': () => overview({ deals_live: 0, mistakes_live: 5 }) });
    render(StatusBar);
    const deals = await screen.findByText('0 live');
    expect(deals.classList.contains('accent')).toBe(false);
    expect(screen.getByText('5').classList.contains('bad')).toBe(true);
  });

  it('points to the setup view while no alert channel is set', async () => {
    fakeApi({ 'GET overview': () => overview({ alerts_configured: false }) });
    render(StatusBar);
    const notice = await screen.findByRole('link', { name: 'no alert channel set' });
    expect(notice.getAttribute('href')).toBe('#/setup');
  });

  it('says when scanning is paused', async () => {
    fakeApi({ 'GET overview': () => overview({ scan_enabled: false }) });
    render(StatusBar);
    expect((await screen.findByText('paused')).classList.contains('notice')).toBe(true);
  });

  it('says when the live connection is down, and only then', async () => {
    fakeApi({ 'GET overview': () => overview() });
    render(StatusBar);
    expect(bar()).toContain('disconnected');
    live.connected = true;
    await vi.waitFor(() => {
      expect(bar()).not.toContain('disconnected');
    });
  });

  it('says why the counts are missing when the server cannot be reached', async () => {
    fakeApi({ 'GET overview': unreachable });
    render(StatusBar);
    await screen.findByRole('alert');
    expect(alerts()).toEqual(['could not load: Failed to fetch']);
  });

  it('keeps the last counts when a refresh fails, and recovers on the next one', async () => {
    const api = fakeApi({ 'GET overview': () => overview() });
    render(StatusBar);
    await screen.findByText('3 live');
    api.serve('GET overview', rejection(502, 'upstream timed out'));
    vi.advanceTimersByTime(REFRESH_MS);
    await screen.findByRole('alert');
    expect(bar()).toContain('3 live');
    api.serve('GET overview', () => overview({ deals_live: 4 }));
    vi.advanceTimersByTime(REFRESH_MS);
    await screen.findByText('4 live');
    expect(alerts()).toEqual([]);
  });
});
