<script lang="ts">
  import BarChart from '../../components/BarChart.svelte';
  import Panel from '../../components/Panel.svelte';
  import type { Bar } from '../../lib/chart';
  import { monthDay, stopsLabel, weekday } from '../../lib/format';
  import type { Fare } from '../../lib/types';

  const BELOW_TYPICAL_Z = -1;

  let { fares }: { fares: Fare[] } = $props();

  const bars = $derived(fares.map(toBar));

  function toBar(fare: Fare): Bar {
    return {
      label: monthDay(fare.depart_date),
      value: fare.price,
      emphasised: (fare.z ?? 0) <= BELOW_TYPICAL_Z,
      detail: `${weekday(fare.depart_date)} ${fare.airline} ${stopsLabel(fare.stops)}`,
    };
  }
</script>

<Panel title="one-way fares by departure" note="highlighted bars sit below typical">
  {#if bars.length}
    <BarChart {bars} label="one-way fare by departure date" />
  {:else}
    <div class="dim">No one-way fares stored.</div>
  {/if}
</Panel>
