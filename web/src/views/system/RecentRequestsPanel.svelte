<script lang="ts">
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { age } from '../../lib/format';
  import type { Probe } from '../../lib/types';

  const COLUMNS = ['age', 'src', 'why', 'request', 'quotes', 'ms', 'error'];
  const NUMERIC_COLUMNS = ['quotes', 'ms'];
  const PROVIDER_LETTERS = 4;
  const ERROR_LETTERS = 70;

  let { probes }: { probes: Probe[] } = $props();
</script>

<Panel title="recent requests">
  <table>
    <thead><HeaderRow labels={COLUMNS} numeric={NUMERIC_COLUMNS} /></thead>
    <tbody>
      {#each probes as probe (probe.id)}
        <tr class={{ bad: !probe.ok }}>
          <td class="dim">{age(probe.at)}</td>
          <td>{probe.provider.slice(0, PROVIDER_LETTERS)}</td>
          <td class="dim">{probe.purpose}</td>
          <td>{probe.label}</td>
          <td class="num">{probe.quotes}</td>
          <td class="num dim">{probe.elapsed_ms}</td>
          <td class="bad">{probe.error.slice(0, ERROR_LETTERS)}</td>
        </tr>
      {/each}
    </tbody>
  </table>
</Panel>
