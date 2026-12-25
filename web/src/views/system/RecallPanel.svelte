<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { age, timeSpan, usd, zScore } from '../../lib/format';
  import type { Recall, RecallRow } from '../../lib/types';

  type Cause = NonNullable<RecallRow['cause']>;

  const COLUMNS = ['posted', 'deal', 'outcome', 'delay'];
  const NUMERIC_COLUMNS = ['delay'];
  const TITLE_LETTERS = 80;

  let { recall }: { recall: Recall } = $props();

  const outcomeCounts = $derived(
    Object.entries(recall.summary)
      .map(([outcome, count]) => `${count} ${outcome}`)
      .join(', '),
  );
  const causeCounts = $derived(Object.entries(recall.causes));

  function delay(row: RecallRow): string {
    return row.delay_s === null ? '' : timeSpan(Math.abs(row.delay_s));
  }

  function coverNote(cause: Cause): string {
    if (!cause.cover) return '';
    if (cause.cover_age_s === null) return `slot ${cause.cover}`;
    return `slot ${cause.cover} ran ${timeSpan(cause.cover_age_s)} before the post`;
  }

  function sightingNote(cause: Cause): string {
    if (cause.seen_price === null) return '';
    return `saw ${usd(cause.seen_price)} at z ${zScore(cause.seen_z)}`;
  }

  function causeDetails(cause: Cause): string {
    return [coverNote(cause), sightingNote(cause)].filter(Boolean).join(', ');
  }
</script>

<Panel title="published deals against own detection" note={outcomeCounts}>
  {#if causeCounts.length}
    <div class="row causes dim">
      <span>late or missed</span>
      {#each causeCounts as [cause, count] (cause)}
        <span><span class="count">{count}</span> {cause}</span>
      {/each}
    </div>
  {/if}
  <table>
    <thead><HeaderRow labels={COLUMNS} numeric={NUMERIC_COLUMNS} /></thead>
    <tbody>
      {#each recall.rows as row (row.link)}
        <tr>
          <td class="num dim">{age(row.posted_at)}</td>
          <td class="deal">
            <ExternalLink href={row.link}>{row.title.slice(0, TITLE_LETTERS)}</ExternalLink>
            {#if row.cause}
              <div>
                <span class="notice">{row.cause.cause}</span>
                <span class="dim">{causeDetails(row.cause)}</span>
              </div>
            {/if}
          </td>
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

<style>
  .causes {
    margin-bottom: 0.4rem;
  }
  .count {
    color: var(--ink);
  }
  .deal {
    white-space: normal;
  }
  td {
    vertical-align: top;
  }
</style>
