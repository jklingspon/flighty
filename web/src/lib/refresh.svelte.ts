import { loadFailure } from './api';
import { trackPulse, type Pulse } from './live.svelte';

export function refreshEvery(intervalMs: number, task: () => void): () => void {
  task();
  const timer = setInterval(task, intervalMs);
  return () => {
    clearInterval(timer);
  };
}

export function createQuery<T>(initial: T, fetchLatest: () => Promise<T>, refetchOn?: Pulse) {
  let value = $state(initial);
  let error = $state('');
  let requestsSent = 0;

  function accept(fetched: T): void {
    value = fetched;
    error = '';
  }

  async function refresh(): Promise<void> {
    requestsSent += 1;
    const request = requestsSent;
    const isLatest = () => request === requestsSent;
    try {
      const fetched = await fetchLatest();
      if (isLatest()) accept(fetched);
    } catch (failure) {
      if (isLatest()) error = loadFailure(failure);
    }
  }

  $effect(() => {
    if (refetchOn) trackPulse(refetchOn);
    void refresh();
  });

  return {
    get value() {
      return value;
    },
    get error() {
      return error;
    },
    refresh,
  };
}
