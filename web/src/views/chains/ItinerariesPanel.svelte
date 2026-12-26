<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import Panel from '../../components/Panel.svelte';
  import { bagNote, dayAndDate, flightSummary, routeLabel, usd } from '../../lib/format';
  import { shareOf } from '../../lib/math';
  import type { ChainSolution } from '../../lib/types';

  let { solution }: { solution: ChainSolution | null } = $props();

  const coveragePercent = $derived(
    solution ? shareOf(solution.coverage.known, solution.coverage.needed) * 100 : 0,
  );
</script>

<Panel title="itineraries" note="cheapest per visiting order">
  {#if solution}
    <div class="row coverage">
      <span class="dim">fare coverage {solution.coverage.known}/{solution.coverage.needed}</span>
      <div class="meter"><div class="fill" style:width="{coveragePercent}%"></div></div>
      {#if solution.progress.queued}
        <span class="notice">{solution.progress.queued} searches pending</span>
      {/if}
    </div>
    {#each solution.itineraries as itinerary, rank (itinerary.order.join())}
      <div class="itinerary">
        <div class="row">
          <span class={['tag', rank === 0 ? 'accent' : 'dim']}>#{rank + 1}</span>
          <span class="total">{usd(itinerary.total)}</span>
          {#if itinerary.bag_fees}
            <span class="notice">{bagNote(itinerary.bag_fees)}</span>
          {/if}
          <span class="dim">{itinerary.order.join(' > ')}</span>
        </div>
        <table>
          <tbody>
            {#each itinerary.legs as leg (leg.date + leg.origin)}
              <tr>
                <td class="route">{routeLabel(leg.origin, leg.destination)}</td>
                <td class="date">{dayAndDate(leg.date)}</td>
                <td class="airline">{leg.airline}</td>
                <td class="dim flight">{flightSummary(leg)}</td>
                <td class="num">{usd(leg.price)}</td>
                <td><ExternalLink href={leg.link}>book</ExternalLink></td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {:else}
      <div class="dim">
        No complete itinerary with the fares stored so far. Scan missing legs and wait for the
        searches.
      </div>
    {/each}
  {:else}
    <div class="dim">Set the stops and press solve.</div>
  {/if}
</Panel>

<style>
  .meter {
    flex: 1;
    height: 2px;
    background: var(--rule);
  }
  .fill {
    height: 100%;
    background: var(--ink);
  }
  .coverage {
    margin-bottom: 0.6rem;
  }
  .itinerary {
    border-top: 1px solid var(--rule);
    padding: 0.6rem 0;
  }
  .route {
    min-width: 12ch;
  }
  .date {
    min-width: 17ch;
  }
  .airline {
    min-width: 26ch;
  }
  .flight {
    width: 100%;
    white-space: normal;
  }
  .total {
    font-size: 1.4rem;
  }
</style>
