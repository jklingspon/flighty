<script lang="ts">
  import { get } from '../lib/api';
  import { isEnabledOrigin } from '../lib/groups';
  import { createQuery } from '../lib/refresh.svelte';
  import type { Airport, Group, RadarFare, TripKind } from '../lib/types';
  import DestinationsPanel from './radar/DestinationsPanel.svelte';
  import MapPanel from './radar/MapPanel.svelte';

  let kind = $state<TripKind>('rt');
  let selectedOrigins = $state<string[]>([]);
  let continent = $state<string | null>(null);
  let onlyBelowTypical = $state(true);

  const origins = createQuery<Airport[]>([], enabledOriginAirports);
  const fares = createQuery<RadarFare[]>([], bestFares, 'jobPulse');
  const shown = $derived(fares.value.filter(isShown));

  async function enabledOriginAirports(): Promise<Airport[]> {
    const groups = await get<Group[]>('groups');
    return groups.filter(isEnabledOrigin).flatMap((group) => group.places);
  }

  function bestFares(): Promise<RadarFare[]> {
    return get('radar', { kind, origins: selectedOrigins.join(',') });
  }

  function isBelowTypical(fare: RadarFare): boolean {
    return fare.expected !== null && fare.price < fare.expected;
  }

  function isShown(fare: RadarFare): boolean {
    const inContinent = continent === null || fare.continent === continent;
    return inContinent && (!onlyBelowTypical || isBelowTypical(fare));
  }
</script>

<div class="layout">
  <MapPanel
    fares={shown}
    origins={origins.value}
    error={origins.error}
    bind:kind
    bind:selectedOrigins
  />
  <DestinationsPanel fares={shown} error={fares.error} bind:continent bind:onlyBelowTypical />
</div>

<style>
  .layout {
    display: grid;
    grid-template-columns: minmax(0, 0.6fr) minmax(0, 1.6fr);
    gap: var(--gap);
    height: 100%;
  }
  @media (max-width: 1450px) {
    .layout {
      grid-template-columns: minmax(0, 1fr);
      height: auto;
    }
    .layout :global(.map) {
      max-width: 40rem;
    }
  }
</style>
