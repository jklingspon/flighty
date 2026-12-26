<script lang="ts">
  import Panel from '../../components/Panel.svelte';
  import { get } from '../../lib/api';
  import { createQuery } from '../../lib/refresh.svelte';
  import { monthName, monthsFrom, seasonTone } from '../../lib/seasons';
  import type { GroupSeason, SeasonMonth, TripKind } from '../../lib/types';

  let { kind }: { kind: TripKind } = $props();

  const months = monthsFrom(new Date().getMonth());
  const seasons = createQuery<GroupSeason[]>([], () => get('seasons', { kind }), 'jobPulse');

  function monthOf(season: GroupSeason, month: string): SeasonMonth | undefined {
    return season.months.find((found) => found.month === month);
  }

  function changeLabel(change: number): string {
    const points = Math.round(change * 100);
    return points > 0 ? `+${points}` : String(points);
  }
</script>

{#snippet monthCell(priced: SeasonMonth | undefined)}
  {#if priced && priced.change !== null}
    <td class={seasonTone(priced.change)} title="{priced.trips} trips priced">
      {changeLabel(priced.change)}
    </td>
  {:else}
    <td></td>
  {/if}
{/snippet}

<Panel
  title="cheap months"
  note="percent against the group's price over the whole year"
  error={seasons.error}
>
  <table>
    <thead>
      <tr>
        <th scope="col">group</th>
        {#each months as month (month)}<th scope="col">{monthName(month)}</th>{/each}
      </tr>
    </thead>
    <tbody>
      {#each seasons.value as season (season.group)}
        <tr>
          <th scope="row" title={season.group}>{season.group}</th>
          {#each months as month (month)}
            {@render monthCell(monthOf(season, month))}
          {/each}
        </tr>
      {:else}
        <tr><td colspan="13" class="dim">No month has enough prices yet.</td></tr>
      {/each}
    </tbody>
  </table>
</Panel>

<style>
  th,
  td {
    padding: 0.12rem 0.3ch;
    text-align: center;
    border: 1px solid var(--page);
  }
  th {
    position: static;
    font-size: 0.92em;
  }
  th:first-child {
    max-width: 16ch;
    padding-left: 0;
    overflow: hidden;
    text-align: left;
    text-overflow: ellipsis;
  }
  tbody th {
    color: var(--ink);
  }
  .cheapest {
    background: color-mix(in srgb, var(--below-strong) 52%, var(--page));
  }
  .cheap {
    background: color-mix(in srgb, var(--below-strong) 24%, var(--page));
  }
  .usual {
    background: var(--raised);
    color: var(--dim);
  }
  .dear {
    background: color-mix(in srgb, var(--above-strong) 24%, var(--page));
  }
  .dearest {
    background: color-mix(in srgb, var(--above-strong) 48%, var(--page));
  }
</style>
