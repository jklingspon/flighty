<script lang="ts">
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { age, percent, tripKindName } from '../../lib/format';
  import type { SourceAudit } from '../../lib/types';

  const COLUMNS = ['source', 'trip', 'checks', 'matched', 'verdict', 'last'];
  const NUMERIC_COLUMNS = ['checks', 'matched', 'last'];

  let { audit }: { audit: SourceAudit[] } = $props();
</script>

<Panel title="source accuracy" note="stored prices re-checked against a live search over 7 days">
  <table>
    <thead><HeaderRow labels={COLUMNS} numeric={NUMERIC_COLUMNS} /></thead>
    <tbody>
      {#each audit as row (row.source + row.kind)}
        <tr>
          <td>{row.source}</td>
          <td class="dim">{tripKindName(row.kind)}</td>
          <td class="num">{row.checks}</td>
          <td class="num">{percent(row.rate)}</td>
          <td class={row.trusted ? 'ok' : 'bad'}>{row.trusted ? 'trusted' : 'excluded'}</td>
          <td class="num dim">{age(row.last_at)}</td>
        </tr>
      {:else}
        <tr>
          <td colspan="6" class="dim">
            No checks yet. The first run happens within an hour of start.
          </td>
        </tr>
      {/each}
    </tbody>
  </table>
</Panel>
