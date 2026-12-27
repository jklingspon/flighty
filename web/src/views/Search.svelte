<script module lang="ts">
  let lastQuery = '';
</script>

<script lang="ts">
  import { untrack } from 'svelte';
  import { get, send } from '../lib/api';
  import { createAttempt } from '../lib/attempt.svelte';
  import { filledIn, fromQuery, NO_FILTER, toQuery } from '../lib/fareFilter';
  import { trackPulse } from '../lib/live.svelte';
  import { createQuery } from '../lib/refresh.svelte';
  import { hrefTo } from '../lib/router.svelte';
  import type { FareSearch, Group } from '../lib/types';
  import FilterPanel from './search/FilterPanel.svelte';
  import ResultsPanel from './search/ResultsPanel.svelte';

  let { query }: { query: string } = $props();

  let filter = $state(fromQuery(untrack(() => query) || lastQuery));
  let applied = $state.raw($state.snapshot(untrack(() => filter)));
  let message = $state('');

  const groups = createQuery<Group[]>([], () => get('groups'));
  const found = createQuery<FareSearch | null>(null, () => get('fares', filledIn(applied)));
  const searching = createAttempt();
  const pending = $derived(found.value?.progress.queued ?? 0);
  const groupNames = $derived(groups.value.map((group) => group.name));

  function apply(): void {
    applied = $state.snapshot(filter);
    message = '';
    lastQuery = toQuery(applied);
    history.replaceState(null, '', hrefTo('search', lastQuery));
  }

  function clear(): void {
    filter = { ...NO_FILTER };
    apply();
  }

  function searchLive(): Promise<boolean> {
    return searching.run(async () => {
      const { queued } = await send<{ queued: number }>('POST', 'fares/search', applied);
      message = queued ? '' : 'every date here was priced in the last day';
      await found.refresh();
    });
  }

  $effect(() => {
    trackPulse('jobPulse');
    if (untrack(() => pending)) void found.refresh();
  });
</script>

<div class="layout">
  <FilterPanel
    bind:filter
    {groupNames}
    searching={pending}
    {message}
    failure={groups.error || searching.failure}
    onapply={apply}
    onclear={clear}
    onsearch={searchLive}
  />
  <ResultsPanel found={found.value} error={found.error} bind:per={filter.per} onapply={apply} />
</div>

<style>
  .layout {
    display: grid;
    grid-template-rows: auto minmax(0, 1fr);
    gap: var(--gap);
    height: 100%;
  }
  @media (max-width: 1000px) {
    .layout {
      height: auto;
    }
  }
</style>
