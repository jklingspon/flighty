<script lang="ts">
  import ButtonGroup from '../../components/ButtonGroup.svelte';
  import FareTable from '../../components/FareTable.svelte';
  import Panel from '../../components/Panel.svelte';
  import { createAttempt } from '../../lib/attempt.svelte';
  import type { FareFilter } from '../../lib/fareFilter';
  import { usd } from '../../lib/format';
  import type { FareSearch, OneWayPair } from '../../lib/types';
  import OneWayPairTable from './OneWayPairTable.svelte';

  type Per = FareFilter['per'];
  type PairListing = { label: string; pairs: OneWayPair[] };

  const LISTINGS: { per: Per; label: string }[] = [
    { per: 'date', label: 'cheapest per date' },
    { per: 'destination', label: 'best per destination' },
    { per: 'flight', label: 'every flight' },
  ];

  let {
    found,
    error,
    per = $bindable(),
    onapply,
  }: { found: FareSearch | null; error: string; per: Per; onapply: () => void } = $props();

  const checking = createAttempt();
  let chosenPairs = $state<string | null>(null);
  let choseFares = $state(false);
  const pairListings = $derived(found ? pairListingsOf(found) : []);
  const shownPairs = $derived(
    pairListings.find(({ label }) => label === chosenPairs) ??
      (found?.fares.length || choseFares ? undefined : pairListings[0]),
  );
  const note = $derived(found ? countLabel(found) : '');

  function countLabel({ total, fares }: FareSearch): string {
    const count = total.toLocaleString('en-US');
    return total > fares.length ? `the ${fares.length} cheapest of ${count}` : `${count} found`;
  }

  function pairListingsOf({ one_way_pairs, open_jaws }: FareSearch): PairListing[] {
    const listings = [
      { label: 'two one-ways', pairs: one_way_pairs },
      { label: 'back from another city', pairs: open_jaws },
    ];
    return listings.filter(({ pairs }) => pairs.length);
  }

  function cheapest(pairs: OneWayPair[]): string {
    return usd(Math.min(...pairs.map((pair) => pair.price)));
  }

  function list(next: Per): void {
    chosenPairs = null;
    choseFares = true;
    per = next;
    onapply();
  }
</script>

<Panel title="fares" {note} error={error || checking.failure}>
  {#snippet actions()}
    <ButtonGroup label="listing">
      {#each LISTINGS as listing (listing.per)}
        <button
          class={{ active: !shownPairs && per === listing.per }}
          aria-pressed={!shownPairs && per === listing.per}
          onclick={() => list(listing.per)}
        >
          {listing.label}
        </button>
      {/each}
      {#each pairListings as { label, pairs } (label)}
        <button
          class={{ active: shownPairs?.label === label }}
          aria-pressed={shownPairs?.label === label}
          onclick={() => (chosenPairs = label)}
        >
          {label} from {cheapest(pairs)}
        </button>
      {/each}
    </ButtonGroup>
  {/snippet}
  {#if shownPairs}
    <OneWayPairTable pairs={shownPairs.pairs} />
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
