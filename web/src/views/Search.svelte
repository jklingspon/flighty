<script module lang="ts">
  let lastQuery = '';
</script>

<script lang="ts">
  import { untrack } from 'svelte';
  import { get, send } from '../lib/api';
  import { createAttempt } from '../lib/attempt.svelte';
  import {
    filledIn,
    fromQuery,
    isOneDay,
    NO_FILTER,
    toQuery,
    type FareFilter,
  } from '../lib/fareFilter';
  import { trackPulse } from '../lib/live.svelte';
  import { createQuery } from '../lib/refresh.svelte';
  import { hrefTo } from '../lib/router.svelte';
  import type { FareSearch, Group } from '../lib/types';
  import FilterPanel from './search/FilterPanel.svelte';
  import ResultsPanel from './search/ResultsPanel.svelte';

  type Answer = FareSearch & { question: string };

  let { query }: { query: string } = $props();

  let filter = $state(fromQuery(untrack(() => query) || lastQuery));
  let applied = $state.raw($state.snapshot(untrack(() => filter)));
  let message = $state('');
  let lastSearchedUnasked = '';

  const groups = createQuery<Group[]>([], () => get('groups'));
  const found = createQuery<Answer | null>(null, () => ask(applied));
  const searching = createAttempt();
  const pending = $derived(found.value?.progress.queued ?? 0);
  const groupNames = $derived(groups.value.map((group) => group.name));

  async function ask(filter: FareFilter): Promise<Answer> {
    const fares = await get<FareSearch>('fares', filledIn(filter));
    return { ...fares, question: toQuery(filter) };
  }

  function wasNeverSearched({ question, total, progress }: Answer): boolean {
    const isCurrent = question === toQuery(applied);
    const hasSearches = progress.queued + progress.finished > 0;
    const isIncomplete = total === 0 || isOneDay(applied);
    return isCurrent && isIncomplete && !hasSearches && question !== lastSearchedUnasked;
  }

  function apply(): void {
    applied = $state.snapshot(filter);
    message = '';
    lastQuery = toQuery(applied);
    history.replaceState(null, '', hrefTo('search', lastQuery));
  }

  function applyFields(): void {
    if (isOneDay(filter) !== isOneDay(applied)) filter.per = isOneDay(filter) ? 'flight' : 'date';
    apply();
  }

  function clear(): void {
    filter = { ...NO_FILTER };
    apply();
  }

  function searchLive(): Promise<boolean> {
    return searching.run(async () => {
      const { queued } = await send<{ queued: number }>('POST', 'fares/search', applied);
      message = queued ? '' : 'there is no date to search in this period';
      await found.refresh();
    });
  }

  $effect(() => {
    const answer = found.value;
    if (!answer || !applied.destinations.trim() || !wasNeverSearched(answer)) return;
    lastSearchedUnasked = answer.question;
    void searchLive();
  });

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
    googlePausedUntil={found.value?.google_paused_until ?? 0}
    {message}
    failure={groups.error || searching.failure}
    onapply={applyFields}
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
