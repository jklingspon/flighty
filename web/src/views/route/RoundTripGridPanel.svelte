<script lang="ts">
  import Heatmap from '../../components/Heatmap.svelte';
  import Panel from '../../components/Panel.svelte';
  import type { Fare } from '../../lib/types';

  let { fares }: { fares: Fare[] } = $props();
</script>

<Panel title="round trips by departure and length" note="{fares.length} current fares">
  {#if fares.length}
    <Heatmap {fares} />
  {:else}
    <div class="dim">No round-trip fares stored. Use sweep dates to fill this grid.</div>
  {/if}
</Panel>
