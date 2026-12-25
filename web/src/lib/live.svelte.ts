type LiveMessage = { topic: string };
export type Pulse = 'dealPulse' | 'jobPulse';

const EVENTS_URL = '/api/events';
const RECONNECT_MS = 5000;

export const live = $state({ connected: false, dealPulse: 0, jobPulse: 0 });

export function trackPulse(pulse: Pulse): number {
  return live[pulse];
}

function isLiveMessage(message: unknown): message is LiveMessage {
  if (typeof message !== 'object' || message === null) return false;
  return 'topic' in message && typeof message.topic === 'string';
}

function handle(message: unknown): void {
  if (!isLiveMessage(message)) return;
  if (message.topic === 'deal') live.dealPulse += 1;
  if (message.topic === 'job') live.jobPulse += 1;
}

export function connectLive(): () => void {
  let source: EventSource | undefined;
  let reconnect: ReturnType<typeof setTimeout> | undefined;

  function open(): void {
    source = new EventSource(EVENTS_URL);
    source.onopen = () => {
      live.connected = true;
    };
    source.onmessage = (event: MessageEvent<string>) => {
      handle(JSON.parse(event.data));
    };
    source.onerror = reconnectLater;
  }

  function reconnectLater(): void {
    live.connected = false;
    source?.close();
    reconnect = setTimeout(open, RECONNECT_MS);
  }

  open();
  return () => {
    clearTimeout(reconnect);
    source?.close();
    live.connected = false;
  };
}
