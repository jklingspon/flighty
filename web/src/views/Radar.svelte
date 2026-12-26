<script lang="ts">
  import { get } from '../lib/api';
  import { isEnabledOrigin } from '../lib/groups';
  import { createQuery } from '../lib/refresh.svelte';
  import { discount } from '../lib/scoring';
  import type { Airport, Group, RadarFare, TripKind } from '../lib/types';
  import DestinationsPanel from './radar/DestinationsPanel.svelte';
  import MapPanel from './radar/MapPanel.svelte';
  import SeasonsPanel from './radar/SeasonsPanel.svelte';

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
    return (discount(fare) ?? 0) < 0;
  }

  function isShown(fare: RadarFare): boolean {
    const inContinent = continent === null || fare.continent === continent;
    return inContinent && (!onlyBelowTypical || isBelowTypical(fare));
  }
</script>

<div class="layout">
  <div class="left">
    <MapPanel
      fares={shown}
      origins={origins.value}
      error={origins.error}
      bind:kind
      bind:selectedOrigins
    />
    <SeasonsPanel {kind} />
  </div>
  <DestinationsPanel fares={shown} error={fares.error} bind:continent bind:onlyBelowTypical />
</div>

<style>
  .layout {
    display: grid;
    grid-template-columns: minmax(0, 0.5fr) minmax(0, 1fr);
    gap: calc(1.6 * var(--gap));
    height: 100%;
  }
  .left {
    display: grid;
    grid-template-rows: auto minmax(0, 1fr);
    gap: var(--gap);
    min-height: 0;
  }
  @media (max-width: 1450px) {
    .layout {
      grid-template-columns: minmax(0, 1fr);
      height: auto;
    }
    .left {
      grid-template-columns: repeat(2, minmax(0, 1fr));
      grid-template-rows: auto;
    }
  }
  @media (max-width: 1000px) {
    .left {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
