<script lang="ts">
  import Choice from '../../components/Choice.svelte';
  import Panel from '../../components/Panel.svelte';
  import SortHeaderRow from '../../components/SortHeaderRow.svelte';
  import { createAttempt } from '../../lib/attempt.svelte';
  import { discount } from '../../lib/scoring';
  import { createSort, type Column, type HeaderCell } from '../../lib/sort.svelte';
  import type { RadarFare } from '../../lib/types';
  import DestinationRow from './DestinationRow.svelte';

  const CONTINENTS = ['NA', 'SA', 'EU', 'AS', 'AF', 'OC'];
  const CONTINENT_OPTIONS: { value: string | null; label: string }[] = [
    { value: null, label: 'all' },
    ...CONTINENTS.map((code) => ({ value: code, label: code })),
  ];
  const TYPICAL_OPTIONS = [
    { value: true, label: 'below typical' },
    { value: false, label: 'every fare' },
  ];

  const Z_COLUMN: Column<RadarFare> = { label: 'z', value: (fare) => fare.z, numeric: true };
  const COLUMNS: HeaderCell<RadarFare>[] = [
    [
      { label: 'route', value: (fare) => fare.origin + fare.destination },
      { label: 'city', value: (fare) => fare.city },
    ],
    { label: 'price', value: (fare) => fare.price, numeric: true },
    { label: 'typical', value: (fare) => fare.expected, numeric: true },
    [{ label: 'off', value: discount, numeric: true }, Z_COLUMN],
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

  let {
    fares,
    error,
    continent = $bindable(),
    onlyBelowTypical = $bindable(),
  }: {
    fares: RadarFare[];
    error: string;
    continent: string | null;
    onlyBelowTypical: boolean;
  } = $props();

  const checking = createAttempt();
  const sort = createSort(Z_COLUMN);
  const ranked = $derived(sort.apply(fares));
</script>

<Panel title="destinations" note="{ranked.length} priced" error={error || checking.failure}>
  {#snippet actions()}
    <Choice
      label="price against typical"
      options={TYPICAL_OPTIONS}
      bind:selected={onlyBelowTypical}
    />
    <span class="divider"></span>
    <Choice label="continent" options={CONTINENT_OPTIONS} bind:selected={continent} />
  {/snippet}
  <table>
    <thead>
      <SortHeaderRow {sort} columns={COLUMNS} actionColumns={1} />
    </thead>
    <tbody>
      {#each ranked as fare (fare.destination)}
        <DestinationRow {fare} {checking} />
      {:else}
        <tr>
          <td colspan="8" class="dim">
            No fare below its typical price here yet. Choose every fare to see all stored prices.
          </td>
        </tr>
      {/each}
    </tbody>
  </table>
</Panel>
