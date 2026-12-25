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
  let requestsSent = 0;

  async function refresh(): Promise<void> {
    requestsSent += 1;
    const request = requestsSent;
    const fetched = await fetchLatest();
    const isLatest = request === requestsSent;
    if (isLatest) value = fetched;
  }

  $effect(() => {
    if (refetchOn) trackPulse(refetchOn);
    void refresh();
  });

  return {
    get value() {
      return value;
    },
    refresh,
  };
}
