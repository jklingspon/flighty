<script lang="ts">
  import ButtonGroup from '../../components/ButtonGroup.svelte';
  import FareTable from '../../components/FareTable.svelte';
  import Panel from '../../components/Panel.svelte';
  import { createAttempt } from '../../lib/attempt.svelte';
  import type { FareFilter } from '../../lib/fareFilter';
  import { usd } from '../../lib/format';
  import type { FareSearch } from '../../lib/types';
  import OneWayPairTable from './OneWayPairTable.svelte';

  type Per = FareFilter['per'];

  const LISTINGS: { per: Per; label: string }[] = [
    { per: 'date', label: 'every date' },
    { per: 'destination', label: 'best per destination' },
  ];

  let {
    found,
    error,
    per = $bindable(),
    onapply,
  }: { found: FareSearch | null; error: string; per: Per; onapply: () => void } = $props();

  const checking = createAttempt();
  let choosesPairs = $state<boolean | null>(null);
  const pairs = $derived(found?.one_way_pairs ?? []);
  const cheapestPair = $derived(Math.min(...pairs.map((pair) => pair.price)));
  const showsPairs = $derived(pairs.length > 0 && (choosesPairs ?? found?.fares.length === 0));
  const note = $derived(found ? countLabel(found) : '');

  function countLabel({ total, fares }: FareSearch): string {
    const count = total.toLocaleString('en-US');
    return total > fares.length ? `the ${fares.length} cheapest of ${count}` : `${count} found`;
  }

  function list(next: Per): void {
    choosesPairs = false;
    per = next;
    onapply();
  }
</script>

<Panel title="fares" {note} error={error || checking.failure}>
  {#snippet actions()}
    <ButtonGroup label="listing">
      {#each LISTINGS as listing (listing.per)}
        <button
          class={{ active: !showsPairs && per === listing.per }}
          aria-pressed={!showsPairs && per === listing.per}
          onclick={() => list(listing.per)}
        >
          {listing.label}
        </button>
      {/each}
      {#if pairs.length}
        <button
          class={{ active: showsPairs }}
          aria-pressed={showsPairs}
          onclick={() => (choosesPairs = true)}
        >
          two one-ways from {usd(cheapestPair)}
        </button>
      {/if}
    </ButtonGroup>
  {/snippet}
  {#if showsPairs}
    <OneWayPairTable {pairs} />
  {:else}
    <FareTable fares={found?.fares ?? []} firstSort="price" {checking}>
      {#snippet empty()}
        {#if found?.progress.queued}
          No stored fare fits. A live search is under way, and its fares appear here.
        {:else if found?.progress.finished}
          Neither the stored fares nor a live search has a trip that fits.
        {:else if found}
          No stored fare fits. Name a destination to search live.
        {:else}
          Loading.
        {/if}
      {/snippet}
    </FareTable>
  {/if}
</Panel>
