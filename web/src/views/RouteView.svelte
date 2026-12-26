<script lang="ts">
  import FailureNote from '../components/FailureNote.svelte';
  import { get, send } from '../lib/api';
  import { createAttempt } from '../lib/attempt.svelte';
  import { createQuery } from '../lib/refresh.svelte';
  import type { RouteData } from '../lib/types';
  import BookingWindowPanel from './route/BookingWindowPanel.svelte';
  import CurrentFaresPanel from './route/CurrentFaresPanel.svelte';
  import OneWayFaresPanel from './route/OneWayFaresPanel.svelte';
  import PriceHistoryPanel from './route/PriceHistoryPanel.svelte';
  import RoundTripGridPanel from './route/RoundTripGridPanel.svelte';
  import RouteBar from './route/RouteBar.svelte';
  import TrackedFlightsPanel from './route/TrackedFlightsPanel.svelte';
  import TripLengthPanel from './route/TripLengthPanel.svelte';
  import UsualPricesPanel from './route/UsualPricesPanel.svelte';

  let { origin, destination }: { origin: string; destination: string } = $props();

  let message = $state('');

  const route = createQuery<RouteData | null>(null, loadRoute, 'jobPulse');
  const data = $derived(route.value);
  const sweeping = createAttempt();

  async function loadRoute(): Promise<RouteData | null> {
    if (!origin || !destination) return null;
    return get<RouteData>('route', { origin, destination });
  }

  function sweep(): Promise<boolean> {
    message = '';
    return sweeping.run(async () => {
      const queue = { origin, destination };
      const result = await send<{ queued: number }>('POST', 'route/sweep', queue);
      message = `${result.queued} searches queued`;
      await route.refresh();
    });
  }
</script>

<div class="layout">
  <RouteBar {origin} {destination} {data} {message} failure={sweeping.failure} onsweep={sweep} />
  <FailureNote message={route.error} />
  {#if !data}
    <div class="dim">Enter two airport codes, or pick a route from the feed or radar.</div>
  {:else}
    <div class="grid charts">
      <div class="fares">
        <CurrentFaresPanel
          roundTrips={data.round_trips}
          oneWays={data.one_ways}
          onqueued={() => (message = 'live check queued')}
        />
      </div>
      <div class="grid beside-fares">
        <UsualPricesPanel stats={data.stats} lengths={data.lengths} />
        <PriceHistoryPanel history={data.history} tripHistory={data.trip_history} />
      </div>
      <RoundTripGridPanel fares={data.round_trips} />
      <TripLengthPanel lengths={data.lengths} />
      <OneWayFaresPanel fares={data.one_ways} />
      <BookingWindowPanel timing={data.timing.rt ?? data.timing.ow} />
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
  .fares {
    display: grid;
    max-height: 32rem;
  }
  .beside-fares {
    align-content: start;
  }
  .full-width {
    grid-column: 1 / -1;
  }
</style>
