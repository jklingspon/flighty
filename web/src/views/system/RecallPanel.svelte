<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { age, timeSpan } from '../../lib/format';
  import type { Recall, RecallRow } from '../../lib/types';

  const COLUMNS = ['posted', 'deal', 'outcome', 'delay'];
  const NUMERIC_COLUMNS = ['delay'];
  const TITLE_LETTERS = 80;

  let { recall }: { recall: Recall } = $props();

  const outcomeCounts = $derived(
    Object.entries(recall.summary)
      .map(([outcome, count]) => `${count} ${outcome}`)
      .join(', '),
  );

  function delay(row: RecallRow): string {
    return row.delay_s === null ? '' : timeSpan(Math.abs(row.delay_s));
  }
</script>

<Panel title="published deals against own detection" note={outcomeCounts}>
  <table>
    <thead><HeaderRow labels={COLUMNS} numeric={NUMERIC_COLUMNS} /></thead>
    <tbody>
      {#each recall.rows as row (row.link)}
        <tr>
          <td class="num dim">{age(row.posted_at)}</td>
          <td><ExternalLink href={row.link}>{row.title.slice(0, TITLE_LETTERS)}</ExternalLink></td>
          <td class={row.outcome === 'missed' ? 'bad' : 'ok'}>{row.outcome}</td>
          <td class="num dim">{delay(row)}</td>
        </tr>
      {:else}
        <tr>
          <td colspan="4" class="dim">
            No published deal from your origins to your places in the last 30 days.
          </td>
        </tr>
      {/each}
    </tbody>
  </table>
</Panel>
