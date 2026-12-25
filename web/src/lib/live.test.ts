import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { connectLive, live } from './live.svelte';

const RECONNECT_MS = 5000;

class FakeEventSource {
  static opened: FakeEventSource[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;

  constructor(readonly url: string) {
    FakeEventSource.opened.push(this);
  }

  close(): void {
    this.closed = true;
  }

  receive(data: string): void {
    this.onmessage?.({ data });
  }
}

function latestSource(): FakeEventSource {
  const source = FakeEventSource.opened.at(-1);
  if (!source) throw new Error('no event source was opened');
  return source;
}

describe('connectLive', () => {
  let disconnect: () => void;

  beforeEach(() => {
    vi.useFakeTimers();
    vi.stubGlobal('EventSource', FakeEventSource);
    FakeEventSource.opened = [];
    disconnect = connectLive();
  });

  afterEach(() => {
    disconnect();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('listens to the event stream and reports the connection', () => {
    expect(latestSource().url).toBe('/api/events');
    expect(live.connected).toBe(false);
    latestSource().onopen?.();
    expect(live.connected).toBe(true);
  });

  it('ticks the pulse that matches the topic', () => {
    const before = { deal: live.dealPulse, job: live.jobPulse };
    latestSource().receive('{"topic":"deal"}');
    latestSource().receive('{"topic":"job"}');
    latestSource().receive('{"topic":"job"}');
    expect(live.dealPulse - before.deal).toBe(1);
    expect(live.jobPulse - before.job).toBe(2);
  });

  it('ignores topics it does not know and payloads without a topic', () => {
    const before = { deal: live.dealPulse, job: live.jobPulse };
    for (const payload of ['{"topic":"weather"}', '{"topic":7}', '{}', 'null', '"deal"', '[]']) {
      latestSource().receive(payload);
    }
    expect({ deal: live.dealPulse, job: live.jobPulse }).toEqual(before);
  });

  it('closes a failed stream and opens a new one after the wait', () => {
    const failed = latestSource();
    failed.onopen?.();
    failed.onerror?.();
    expect(live.connected).toBe(false);
    expect(failed.closed).toBe(true);
    vi.advanceTimersByTime(RECONNECT_MS - 1);
    expect(FakeEventSource.opened).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(FakeEventSource.opened).toHaveLength(2);
    latestSource().onopen?.();
    expect(live.connected).toBe(true);
  });

  it('closes the stream on disconnect', () => {
    latestSource().onopen?.();
    disconnect();
    expect(latestSource().closed).toBe(true);
    expect(live.connected).toBe(false);
  });

  it('cancels a pending reconnect on disconnect', () => {
    latestSource().onerror?.();
    disconnect();
    vi.advanceTimersByTime(2 * RECONNECT_MS);
    expect(FakeEventSource.opened).toHaveLength(1);
  });
});
