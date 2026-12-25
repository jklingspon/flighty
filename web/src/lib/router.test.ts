import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { go, hrefTo, route, startRouter, viewForDigit } from './router.svelte';

function openHash(hash: string): void {
  location.hash = hash;
  window.dispatchEvent(new HashChangeEvent('hashchange'));
}

describe('hrefTo', () => {
  it('links to a view', () => {
    expect(hrefTo('feed')).toBe('#/feed');
  });

  it('appends the arguments of a view', () => {
    expect(hrefTo('route', 'LAX', 'SEA')).toBe('#/route/LAX/SEA');
  });
});

describe('viewForDigit', () => {
  it('numbers the views from one', () => {
    expect(viewForDigit('1')).toBe('feed');
    expect(viewForDigit('7')).toBe('system');
  });

  it.each(['0', '8', '12', 'a', ''])('has no view for the key "%s"', (key) => {
    expect(viewForDigit(key)).toBeUndefined();
  });
});

describe('router', () => {
  let stopRouter: () => void;

  beforeEach(() => {
    location.hash = '';
    stopRouter = startRouter();
  });

  afterEach(() => {
    stopRouter();
  });

  it('opens the feed when the hash is empty', () => {
    expect(route).toEqual({ view: 'feed', args: [] });
  });

  it('follows the hash to another view', () => {
    openHash('#/radar');
    expect(route.view).toBe('radar');
  });

  it('reads the arguments after the view name', () => {
    openHash('#/route/LAX/SEA');
    expect(route).toEqual({ view: 'route', args: ['LAX', 'SEA'] });
  });

  it('accepts a hash without the leading slash and ignores empty segments', () => {
    openHash('#route//LAX/');
    expect(route).toEqual({ view: 'route', args: ['LAX'] });
  });

  it('falls back to the feed for an unknown view and keeps its arguments', () => {
    openHash('#/nowhere/1');
    expect(route).toEqual({ view: 'feed', args: ['1'] });
  });

  it('clears old arguments when the next view has none', () => {
    openHash('#/route/LAX/SEA');
    openHash('#/system');
    expect(route).toEqual({ view: 'system', args: [] });
  });

  it('writes the hash when asked to go somewhere', () => {
    go('route', 'SAN', 'JFK');
    expect(location.hash).toBe('#/route/SAN/JFK');
  });

  it('stops following the hash once stopped', () => {
    stopRouter();
    openHash('#/setup');
    expect(route.view).toBe('feed');
  });

  it('starts from the hash already in the address', async () => {
    location.hash = '#/skiplag';
    vi.resetModules();
    const reloaded = await import('./router.svelte');
    expect(reloaded.route.view).toBe('skiplag');
  });
});
