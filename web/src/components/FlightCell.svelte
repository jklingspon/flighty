<script lang="ts">
  import { cabinLabel, flightSummary } from '../lib/format';
  import type { FlightDetails } from '../lib/types';

  type Flight = FlightDetails & { airline: string; cabin?: string };

  let { flight }: { flight: Flight } = $props();

  const summary = $derived(flightSummary(flight));
</script>

<td class="flight">
  {flight.airline}
  {#if flight.cabin}<span class="dim">{cabinLabel(flight.cabin)}</span>{/if}
  <div class="second" title={summary}>{summary}</div>
</td>

<style>
  .flight {
    width: 100%;
    min-width: 30ch;
    max-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .second {
    overflow: hidden;
    text-overflow: ellipsis;
  }
  @media (max-width: 1000px) {
    .flight {
      min-width: 18ch;
    }
  }
</style>
