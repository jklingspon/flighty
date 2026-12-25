<script lang="ts">
  import { get, send } from '../lib/api';
  import { createQuery } from '../lib/refresh.svelte';
  import type { RouteData } from '../lib/types';
  import BookingWindowPanel from './route/BookingWindowPanel.svelte';
  import CurrentFaresPanel from './route/CurrentFaresPanel.svelte';
  import OneWayFaresPanel from './route/OneWayFaresPanel.svelte';
  import PriceHistoryPanel from './route/PriceHistoryPanel.svelte';
  import RoundTripGridPanel from './route/RoundTripGridPanel.svelte';
  import RouteBar from './route/RouteBar.svelte';
  import RouteStats from './route/RouteStats.svelte';
  import TrackedFlightsPanel from './route/TrackedFlightsPanel.svelte';
  import TripLengthPanel from './route/TripLengthPanel.svelte';

  let { origin, destination }: { origin: string; destination: string } = $props();

  let message = $state('');

  const route = createQuery<RouteData | null>(null, loadRoute, 'jobPulse');
  const data = $derived(route.value);

  async function loadRoute(): Promise<RouteData | null> {
    if (!origin || !destination) return null;
    return get<RouteData>('route', { origin, destination });
  }

  async function sweep(): Promise<void> {
    const result = await send<{ queued: number }>('POST', 'route/sweep', { origin, destination });
    message = `${result.queued} searches queued`;
    await route.refresh();
  }
</script>

<div class="layout">
  <RouteBar {origin} {destination} {data} {message} onsweep={sweep} />
  {#if !data}
    <div class="dim">Enter two airport codes, or pick a route from the feed or radar.</div>
  {:else}
    <RouteStats stats={data.stats} lengths={data.lengths} />
    <div class="grid charts">
      <RoundTripGridPanel fares={data.round_trips} />
      <TripLengthPanel lengths={data.lengths} />
      <PriceHistoryPanel history={data.history} tripHistory={data.trip_history} />
      <OneWayFaresPanel fares={data.one_ways} />
      <BookingWindowPanel timing={data.timing.rt ?? data.timing.ow} />
      <div class="full-width">
        <CurrentFaresPanel
          roundTrips={data.round_trips}
          oneWays={data.one_ways}
          onqueued={() => (message = 'live check queued')}
        />
      </div>
      <div class="full-width">
        <TrackedFlightsPanel flights={data.flights} />
      </div>
    </div>
  {/if}
</div>

<style>
  .layout {
    display: flex;
    flex-direction: column;
    gap: var(--gap);
  }
  .charts {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  @media (max-width: 1000px) {
    .charts {
      grid-template-columns: minmax(0, 1fr);
    }
  }
  .full-width {
    grid-column: 1 / -1;
  }
</style>
