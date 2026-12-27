<script lang="ts">
  import { untrack, type Snippet } from 'svelte';
  import type { Attempt } from '../lib/attempt.svelte';
  import { fareId } from '../lib/fareFilter';
  import { discount } from '../lib/scoring';
  import { createSort, type Column, type HeaderCell } from '../lib/sort.svelte';
  import type { RadarFare } from '../lib/types';
  import FareRow from './FareRow.svelte';
  import SortHeaderRow from './SortHeaderRow.svelte';

  const PRICE: Column<RadarFare> = { label: 'price', value: (fare) => fare.price, numeric: true };
  const Z: Column<RadarFare> = { label: 'z', value: (fare) => fare.z, numeric: true };
  const FIRST_SORT = { price: PRICE, z: Z };
  const COLUMNS: HeaderCell<RadarFare>[] = [
    [
      { label: 'route', value: (fare) => fare.origin + fare.destination },
      { label: 'city', value: (fare) => fare.city },
    ],
    [PRICE, { label: 'with bag', value: (fare) => fare.price + fare.bag_fee, numeric: true }],
    { label: 'typical', value: (fare) => fare.expected, numeric: true },
    [{ label: 'off', value: discount, numeric: true }, Z],
    [
      { label: 'dates', value: (fare) => fare.depart_date },
      { label: 'nights', value: (fare) => fare.nights ?? 0 },
    ],
    [
      { label: 'airline', value: (fare) => fare.airline },
      { label: 'flight time', value: (fare) => fare.duration_min },
    ],
    { label: 'seen', value: (fare) => -fare.last_seen, numeric: true },
  ];
  const COLUMN_COUNT = COLUMNS.length + 1;

  let {
    fares,
    firstSort,
    checking,
    empty,
  }: {
    fares: RadarFare[];
    firstSort: keyof typeof FIRST_SORT;
    checking: Attempt;
    empty: Snippet;
  } = $props();

  const sort = createSort(FIRST_SORT[untrack(() => firstSort)]);
  const sorted = $derived(sort.apply(fares));
</script>

<table>
  <thead>
    <SortHeaderRow {sort} columns={COLUMNS} actionColumns={1} />
  </thead>
  <tbody>
    {#each sorted as fare (fareId(fare))}
      <FareRow {fare} {checking} />
    {:else}
      <tr><td colspan={COLUMN_COUNT} class="dim">{@render empty()}</td></tr>
    {/each}
  </tbody>
</table>
