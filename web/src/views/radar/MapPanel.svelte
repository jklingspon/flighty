<script lang="ts">
  import ButtonGroup from '../../components/ButtonGroup.svelte';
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
    error,
    kind = $bindable(),
    selectedOrigins = $bindable(),
  }: {
    fares: RadarFare[];
    origins: Airport[];
    error: string;
    kind: TripKind;
    selectedOrigins: string[];
  } = $props();

  function toggleOrigin(iata: string): void {
    selectedOrigins = selectedOrigins.includes(iata)
      ? selectedOrigins.filter((code) => code !== iata)
      : [...selectedOrigins, iata];
  }
</script>

<Panel title="map" {error}>
  {#snippet actions()}
    <Choice label="trip kind" options={KIND_OPTIONS} bind:selected={kind} />
    <span class="divider"></span>
    <ButtonGroup label="origins">
      {#each origins as origin (origin.iata)}
        <button
          class={{ active: selectedOrigins.includes(origin.iata) }}
          aria-pressed={selectedOrigins.includes(origin.iata)}
          onclick={() => toggleOrigin(origin.iata)}
        >
          {origin.iata}
        </button>
      {/each}
    </ButtonGroup>
  {/snippet}
  <WorldMap {fares} {origins} />
</Panel>
