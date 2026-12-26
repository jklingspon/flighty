<script lang="ts">
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { tripKindName, usd } from '../../lib/format';
  import type { RouteStat, TripKind, TripLength } from '../../lib/types';

  const COLUMNS = ['trip', 'lowest', 'typical', 'usual on Google', 'prices seen'];
  const KINDS_IN_ORDER: TripKind[] = ['rt', 'ow'];

  let { stats, lengths }: { stats: Partial<Record<TripKind, RouteStat>>; lengths: TripLength[] } =
    $props();

  const rows = $derived(KINDS_IN_ORDER.flatMap(statOfKind));
  const wellPricedNights = $derived(
    lengths.filter((length) => length.well_priced).map((length) => length.nights),
  );

  function statOfKind(kind: TripKind): (RouteStat & { kind: TripKind })[] {
    const stat = stats[kind];
    return stat ? [{ ...stat, kind }] : [];
  }

  function rangeLabel(range: RouteStat['google_range']): string {
    return range ? `${usd(range[0])} to ${usd(range[1])}` : '';
  }
</script>

<Panel title="usual prices">
  <table>
    <thead><HeaderRow labels={COLUMNS} numeric={COLUMNS.slice(1)} /></thead>
    <tbody>
      {#each rows as stat (stat.kind)}
        <tr>
          <td>{tripKindName(stat.kind)}</td>
          <td class="num"><b>{usd(stat.min_price)}</b></td>
          <td class="num">{usd(stat.expected)}</td>
          <td class="num dim">{rangeLabel(stat.google_range)}</td>
          <td class="num dim">{stat.n}</td>
        </tr>
      {:else}
        <tr><td colspan={COLUMNS.length} class="dim">No prices seen on this route yet.</td></tr>
      {/each}
    </tbody>
  </table>
  {#if wellPricedNights.length}
    <p>
      Stays within 5% of the best price
      <span class="accent">{wellPricedNights.join(', ')} nights</span>
    </p>
  {/if}
</Panel>

<style>
  p {
    margin: 0.5rem 0 0;
    color: var(--dim);
  }
</style>
