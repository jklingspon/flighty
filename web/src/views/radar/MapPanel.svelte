<script lang="ts">
  import Choice from '../../components/Choice.svelte';
  import Panel from '../../components/Panel.svelte';
  import WorldMap from '../../components/WorldMap.svelte';
  import { tripKindName } from '../../lib/format';
  import type { Airport, RadarFare, TripKind } from '../../lib/types';

  const KIND_OPTIONS: { value: TripKind; label: string }[] = [
    { value: 'rt', label: tripKindName('rt') },
    { value: 'ow', label: tripKindName('ow') },
  ];

  let {
    fares,
    origins,
    kind = $bindable(),
    selectedOrigins = $bindable(),
  }: {
    fares: RadarFare[];
    origins: Airport[];
    kind: TripKind;
    selectedOrigins: string[];
  } = $props();

  function toggleOrigin(iata: string): void {
    selectedOrigins = selectedOrigins.includes(iata)
      ? selectedOrigins.filter((code) => code !== iata)
      : [...selectedOrigins, iata];
  }
</script>

<Panel title="map">
  {#snippet actions()}
    <Choice options={KIND_OPTIONS} bind:selected={kind} />
    <span class="divider"></span>
    {#each origins as origin (origin.iata)}
      <button
        class={{ active: selectedOrigins.includes(origin.iata) }}
        aria-pressed={selectedOrigins.includes(origin.iata)}
        onclick={() => toggleOrigin(origin.iata)}
      >
        {origin.iata}
      </button>
    {/each}
  {/snippet}
  <WorldMap {fares} {origins} />
</Panel>
