<script lang="ts">
  import Choice from '../../components/Choice.svelte';
  import Panel from '../../components/Panel.svelte';
  import SortHeaderRow from '../../components/SortHeaderRow.svelte';
  import { get } from '../../lib/api';
  import { tripKindName } from '../../lib/format';
  import { createQuery } from '../../lib/refresh.svelte';
  import { discount } from '../../lib/scoring';
  import { createSort, type Column } from '../../lib/sort.svelte';
  import type { Deal, TripKind } from '../../lib/types';
  import DealRow from './DealRow.svelte';

  type StateFilter = 'active' | 'expired' | 'all';
  type KindFilter = TripKind | 'all';

  const STATE_OPTIONS: { value: StateFilter; label: string }[] = [
    { value: 'active', label: 'active' },
    { value: 'expired', label: 'missed' },
    { value: 'all', label: 'all' },
  ];
  const KIND_OPTIONS: { value: KindFilter; label: string }[] = [
    { value: 'all', label: 'all trips' },
    { value: 'rt', label: tripKindName('rt') },
    { value: 'ow', label: tripKindName('ow') },
  ];

  const Z_COLUMN: Column<Deal> = { label: 'z', value: (deal) => deal.z, numeric: true };
  const COLUMNS: Column<Deal>[] = [
    { label: 'tier', value: (deal) => deal.tier },
    { label: 'route', value: (deal) => deal.origin + deal.destination },
    { label: 'destination', value: (deal) => deal.city },
    { label: 'trip', value: (deal) => deal.nights ?? 0 },
    { label: 'price', value: (deal) => deal.price, numeric: true },
    { label: 'cheaper', value: (deal) => deal.cheaper_nearby?.price ?? deal.price },
    { label: 'typical', value: (deal) => deal.expected, numeric: true },
    { label: 'off', value: discount, numeric: true },
    Z_COLUMN,
    { label: 'dates', value: (deal) => deal.depart_date },
    { label: 'airline', value: (deal) => deal.airline },
    { label: 'cabin', value: (deal) => deal.cabin },
    { label: 'outbound flight', value: (deal) => deal.duration_min },
    { label: 'state', value: (deal) => deal.state },
    { label: 'checked', value: (deal) => deal.verified_at ?? deal.created_at, numeric: true },
  ];

  const DATE_OPTIONS: { value: boolean; label: string }[] = [
    { value: true, label: 'my dates' },
    { value: false, label: 'all dates' },
  ];

  let stateFilter = $state<StateFilter>('active');
  let kindFilter = $state<KindFilter>('all');
  let onlyMyDates = $state(true);

  const deals = createQuery<Deal[]>([], () => get('deals', { state: stateFilter }), 'dealPulse');
  const sort = createSort(Z_COLUMN);
  const shown = $derived(sort.apply(deals.value.filter(matchesKind).filter(matchesDates)));

  const hasOtherDates = $derived(deals.value.some((deal) => !deal.is_travel_time));

  function matchesDates(deal: Deal): boolean {
    return !onlyMyDates || deal.is_travel_time || deal.tier === 'mistake';
  }

  function matchesKind(deal: Deal): boolean {
    return kindFilter === 'all' || deal.kind === kindFilter;
  }
</script>

<Panel
  title="deals"
  note="{shown.length} shown, scored against the cheapest typical price among your airports"
  error={deals.error}
>
  {#snippet actions()}
    <Choice label="deal state" options={STATE_OPTIONS} bind:selected={stateFilter} />
    <span class="divider"></span>
    <Choice label="trip kind" options={KIND_OPTIONS} bind:selected={kindFilter} />
    {#if hasOtherDates}
      <span class="divider"></span>
      <Choice label="travel dates" options={DATE_OPTIONS} bind:selected={onlyMyDates} />
    {/if}
  {/snippet}
  <table>
    <thead>
      <SortHeaderRow {sort} columns={COLUMNS} actionColumns={1} />
    </thead>
    <tbody>
      {#each shown as deal (deal.id)}
        <DealRow {deal} />
      {:else}
        <tr>
          <td colspan="16" class="dim">
            No deals in this view yet. Routes need a few observations before fares are scored.
          </td>
        </tr>
      {/each}
    </tbody>
  </table>
</Panel>
