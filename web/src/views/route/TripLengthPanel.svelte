<script lang="ts">
  import BarChart from '../../components/BarChart.svelte';
  import Panel from '../../components/Panel.svelte';
  import type { Bar } from '../../lib/chart';
  import { shortDate } from '../../lib/format';
  import type { TripLength } from '../../lib/types';

  let { lengths }: { lengths: TripLength[] } = $props();

  const bars = $derived(lengths.map(toBar));

  function toBar(length: TripLength): Bar {
    return {
      label: String(length.nights),
      value: length.price,
      emphasised: length.well_priced,
      detail: `${shortDate(length.depart_date)} to ${shortDate(length.return_date)}`,
    };
  }
</script>

<Panel title="cheapest price by trip length" note="highlighted bars are within 5% of the best">
  {#if bars.length}
    <BarChart {bars} label="cheapest price by trip length in nights" />
  {:else}
    <div class="dim">No round-trip fares stored.</div>
  {/if}
</Panel>
