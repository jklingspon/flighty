<script lang="ts">
  import Stat from '../../components/Stat.svelte';
  import { tripKindName, usd } from '../../lib/format';
  import type { RouteStat, TripKind, TripLength } from '../../lib/types';

  type NamedStat = { name: string; stat: RouteStat };

  const KINDS_IN_ORDER: TripKind[] = ['ow', 'rt'];

  let { stats, lengths }: { stats: Partial<Record<TripKind, RouteStat>>; lengths: TripLength[] } =
    $props();

  const namedStats = $derived(KINDS_IN_ORDER.flatMap(named));
  const wellPricedLengths = $derived(
    lengths
      .filter((length) => length.well_priced)
      .map((length) => `${length.nights}n`)
      .join(' '),
  );

  function named(kind: TripKind): NamedStat[] {
    const stat = stats[kind];
    return stat ? [{ name: tripKindName(kind), stat }] : [];
  }
</script>

<div class="row stats">
  {#each namedStats as { name, stat } (name)}
    <Stat label="{name} typical" value={usd(stat.expected)} />
    <Stat label="{name} lowest" value={usd(stat.min_price)} tone="accent" />
    <Stat label="{name} prices seen" value={stat.n} />
    {#if stat.google_range}
      <Stat
        label="{name}, Google range"
        value="{usd(stat.google_range[0])} to {usd(stat.google_range[1])}"
      />
    {/if}
  {/each}
  {#if wellPricedLengths}
    <Stat label="well-priced lengths" value={wellPricedLengths} tone="notice" />
  {/if}
</div>
