<script lang="ts">
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { percentOrMissing, timeSpanOrMissing } from '../../lib/format';
  import type { DealOutcomes } from '../../lib/types';

  const COLUMNS = [
    'tier',
    'source',
    'opened',
    'confirmed',
    'expired unconfirmed',
    'false alarms',
    'median life',
  ];
  const NUMERIC_COLUMNS = COLUMNS.slice(2);

  let { outcomes }: { outcomes: DealOutcomes[] } = $props();

  function falseAlarmShare(row: DealOutcomes): number | null {
    const checked = row.opened - row.unchecked;
    return checked > 0 ? row.expired_unconfirmed / checked : null;
  }
</script>

<Panel title="deal outcomes" note="deals opened in the last 30 days, by tier and source">
  <table>
    <thead><HeaderRow labels={COLUMNS} numeric={NUMERIC_COLUMNS} /></thead>
    <tbody>
      {#each outcomes as row (row.tier + row.source)}
        <tr>
          <td>{row.tier}</td>
          <td class="dim">{row.source}</td>
          <td class="num">{row.opened}</td>
          <td class="num ok">{row.confirmed}</td>
          <td class="num">{row.expired_unconfirmed}</td>
          <td class="num">{percentOrMissing(falseAlarmShare(row))}</td>
          <td class="num dim">{timeSpanOrMissing(row.median_life_s)}</td>
        </tr>
      {:else}
        <tr><td colspan="7" class="dim">No deal opened in the last 30 days.</td></tr>
      {/each}
    </tbody>
  </table>
</Panel>

<style>
  table :global(th) {
    white-space: normal;
    vertical-align: bottom;
  }
</style>
