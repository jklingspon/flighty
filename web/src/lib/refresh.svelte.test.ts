import { flushSync } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { live } from './live.svelte';
import { createQuery, refreshEvery } from './refresh.svelte';

type Deferred<T> = {
  promise: Promise<T>;
  resolve: (value: T) => void;
  reject: (reason: Error) => void;
};

function deferred<T>(): Deferred<T> {
  let resolve: (value: T) => void = () => undefined;
  let reject: (reason: Error) => void = () => undefined;
  const promise = new Promise<T>((succeed, fail) => {
    resolve = succeed;
    reject = fail;
  });
  return { promise, resolve, reject };
}

async function settled(): Promise<void> {
  await Promise.resolve();
  await Promise.resolve();
  flushSync();
}

describe('refreshEvery', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it('runs the task at once, then on every interval, until stopped', () => {
    vi.useFakeTimers();
    const task = vi.fn();
    const stop = refreshEvery(1000, task);
    expect(task).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(2500);
    expect(task).toHaveBeenCalledTimes(3);
    stop();
    vi.advanceTimersByTime(5000);
    expect(task).toHaveBeenCalledTimes(3);
  });
});

describe('createQuery', () => {
  let destroy: () => void = () => undefined;

  afterEach(() => {
    destroy();
  });

  function mountQuery<T>(initial: T, fetchLatest: () => Promise<T>) {
    const holder: { query?: ReturnType<typeof createQuery<T>> } = {};
    destroy = $effect.root(() => {
      holder.query = createQuery(initial, fetchLatest, 'dealPulse');
    });
    flushSync();
    if (!holder.query) throw new Error('query was not created');
    return holder.query;
  }

  it('holds the initial value until the first answer arrives', async () => {
    const fetchLatest = vi.fn(() => Promise.resolve(['fresh']));
    const query = mountQuery(['initial'], fetchLatest);
    expect(query.value).toEqual(['initial']);
    await settled();
    expect(query.value).toEqual(['fresh']);
    expect(fetchLatest).toHaveBeenCalledTimes(1);
  });

  it('fetches again when state read by the fetch changes', async () => {
    let filter = $state('active');
    const fetchLatest = vi.fn(() => Promise.resolve(`deals that are ${filter}`));
    const query = mountQuery('', fetchLatest);
    await settled();
    filter = 'expired';
    flushSync();
    await settled();
    expect(fetchLatest).toHaveBeenCalledTimes(2);
    expect(query.value).toBe('deals that are expired');
  });

  it('fetches again at every tick of its pulse and ignores the other pulse', async () => {
    const fetchLatest = vi.fn(() => Promise.resolve(0));
    mountQuery(0, fetchLatest);
    await settled();
    live.jobPulse += 1;
    flushSync();
    expect(fetchLatest).toHaveBeenCalledTimes(1);
    live.dealPulse += 1;
    flushSync();
    expect(fetchLatest).toHaveBeenCalledTimes(2);
  });

  it('fetches again on request', async () => {
    const answers = ['first', 'second'];
    const query = mountQuery('', () => Promise.resolve(answers.shift() ?? 'none left'));
    await settled();
    await query.refresh();
    expect(query.value).toBe('second');
  });

  it('drops an answer that arrives after a newer one', async () => {
    const slow = deferred<string>();
    const fast = deferred<string>();
    const pending = [slow.promise, fast.promise];
    const query = mountQuery('', () => pending.shift() ?? Promise.resolve('unexpected'));
    const newer = query.refresh();
    fast.resolve('newer');
    await newer;
    slow.resolve('older');
    await settled();
    expect(query.value).toBe('newer');
  });

  it('reports a failed fetch and keeps the last good value', async () => {
    const answers = [Promise.resolve('good'), Promise.reject(new Error('Bad Gateway'))];
    const query = mountQuery('', () => answers.shift() ?? Promise.resolve('unexpected'));
    await settled();
    await query.refresh();
    expect(query.value).toBe('good');
    expect(query.error).toBe('could not load: Bad Gateway');
  });

  it('clears the failure when the next fetch succeeds', async () => {
    const answers = [Promise.reject(new Error('Bad Gateway')), Promise.resolve('good')];
    const query = mountQuery('', () => answers.shift() ?? Promise.resolve('unexpected'));
    await settled();
    expect(query.error).toBe('could not load: Bad Gateway');
    await query.refresh();
    expect(query.error).toBe('');
    expect(query.value).toBe('good');
  });

  it('drops a failure that arrives after a newer answer', async () => {
    const slow = deferred<string>();
    const pending = [slow.promise, Promise.resolve('newer')];
    const query = mountQuery('', () => pending.shift() ?? Promise.resolve('unexpected'));
    await query.refresh();
    slow.reject(new Error('timed out'));
    await settled();
    expect(query.error).toBe('');
    expect(query.value).toBe('newer');
  });

  it('stops fetching once its owner is destroyed', async () => {
    const fetchLatest = vi.fn(() => Promise.resolve(0));
    mountQuery(0, fetchLatest);
    await settled();
    destroy();
    live.dealPulse += 1;
    flushSync();
    expect(fetchLatest).toHaveBeenCalledTimes(1);
  });
});
