<script lang="ts">
  import ButtonGroup from '../../components/ButtonGroup.svelte';
  import FareTable from '../../components/FareTable.svelte';
  import Panel from '../../components/Panel.svelte';
  import { createAttempt } from '../../lib/attempt.svelte';
  import type { FareFilter } from '../../lib/fareFilter';
  import type { FareSearch } from '../../lib/types';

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
  const note = $derived(found ? countLabel(found) : '');

  function countLabel({ total, fares }: FareSearch): string {
    const count = total.toLocaleString('en-US');
    return total > fares.length ? `the ${fares.length} cheapest of ${count}` : `${count} found`;
  }

  function list(next: Per): void {
    per = next;
    onapply();
  }
</script>

<Panel title="fares" {note} error={error || checking.failure}>
  {#snippet actions()}
    <ButtonGroup label="listing">
      {#each LISTINGS as listing (listing.per)}
        <button
          class={{ active: per === listing.per }}
          aria-pressed={per === listing.per}
          onclick={() => list(listing.per)}
        >
          {listing.label}
        </button>
      {/each}
    </ButtonGroup>
  {/snippet}
  <FareTable fares={found?.fares ?? []} firstSort="price" {checking}>
    {#snippet empty()}
      {#if found}
        No stored fare fits. Name a destination and press search live to price these dates.
      {:else}
        Loading.
      {/if}
    {/snippet}
  </FareTable>
</Panel>
