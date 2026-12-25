import { go } from './router.svelte';

type Routed = { origin: string; destination: string };

const CONTROLS = 'a, button';

function isOnControl(click: MouseEvent): boolean {
  return click.target instanceof Element && click.target.closest(CONTROLS) !== null;
}

export function openRouteFromRow(click: MouseEvent, trip: Routed): void {
  if (isOnControl(click)) return;
  go('route', trip.origin, trip.destination);
}
