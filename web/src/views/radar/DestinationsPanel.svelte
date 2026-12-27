<script lang="ts">
  import Choice from '../../components/Choice.svelte';
  import FareTable from '../../components/FareTable.svelte';
  import Panel from '../../components/Panel.svelte';
  import { createAttempt } from '../../lib/attempt.svelte';
  import type { RadarFare } from '../../lib/types';

  const CONTINENTS = ['NA', 'SA', 'EU', 'AS', 'AF', 'OC'];
  const CONTINENT_OPTIONS: { value: string | null; label: string }[] = [
    { value: null, label: 'all' },
    ...CONTINENTS.map((code) => ({ value: code, label: code })),
  ];
  const TYPICAL_OPTIONS = [
    { value: true, label: 'below typical' },
    { value: false, label: 'every fare' },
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
</script>

<Panel title="destinations" note="{fares.length} priced" error={error || checking.failure}>
  {#snippet actions()}
    <Choice
      label="price against typical"
      options={TYPICAL_OPTIONS}
      bind:selected={onlyBelowTypical}
    />
    <span class="divider"></span>
    <Choice label="continent" options={CONTINENT_OPTIONS} bind:selected={continent} />
  {/snippet}
  <FareTable {fares} firstSort="z" {checking}>
    {#snippet empty()}
      No fare below its typical price here yet. Choose every fare to see all stored prices.
    {/snippet}
  </FareTable>
</Panel>
