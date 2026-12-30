<script lang="ts">
  import { onMount } from 'svelte';
  import { get, loadFailure } from '../lib/api';
  import { createAttempt } from '../lib/attempt.svelte';
  import { live } from '../lib/live.svelte';
  import { shareOf } from '../lib/math';
  import { refreshEvery } from '../lib/refresh.svelte';
  import { hrefTo } from '../lib/router.svelte';
  import type { Overview } from '../lib/types';
  import FailureNote from './FailureNote.svelte';
  import Stat from './Stat.svelte';

  const REFRESH_MS = 15000;

  let overview = $state<Overview | null>(null);
  let t_refreshed = $state('');

  const loading = createAttempt(loadFailure);

  function refresh(): Promise<boolean> {
    return loading.run(async () => {
      overview = await get<Overview>('overview');
      t_refreshed = new Date().toLocaleTimeString('en-US', {
        hour12: false,
        timeZoneName: 'short',
      });
    });
  }

  function count(value: number): string {
    return value.toLocaleString();
  }

  onMount(() => refreshEvery(REFRESH_MS, () => void refresh()));
</script>

<footer>
  {#if overview}
    <Stat
      label="deals"
      value="{overview.deals_live} live"
      tone={overview.deals_live ? 'accent' : ''}
    />
    <Stat
      label="mistake"
      value={overview.mistakes_live}
      tone={overview.mistakes_live ? 'bad' : ''}
    />
    <Stat label="unverified" value={overview.deals_candidate} />
    <Stat label="fares" value="{count(overview.fares_live)} on {count(overview.routes)} routes" />
    <Stat label="hidden-city" value={overview.skiplags} />
    <Stat label="queued" value={overview.jobs_queued} />
    <Stat
      label="requests"
      value="{count(overview.google_today)}/{count(overview.daily_budget)}"
      share={shareOf(overview.google_today, overview.daily_budget)}
    />
    <span class={overview.scan_enabled ? 'ok' : 'notice'}>
      {overview.scan_enabled ? 'scanning' : 'paused'}
    </span>
    {#if !overview.alerts_configured}
      <a class="notice" href={hrefTo('setup')}>no alert channel set</a>
    {/if}
  {/if}
  {#if !live.connected}<span class="bad">disconnected</span>{/if}
  <FailureNote message={loading.failure} />
  <span class="hint dim">1-8 switch view</span>
  <span class="dim">{t_refreshed}</span>
</footer>

<style>
  footer {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 0.1rem 3ch;
    padding: 0.35rem 2ch;
    background: var(--raised);
    border-top: 1px solid var(--rule);
  }
  .hint {
    margin-left: auto;
  }
  @media (max-width: 1400px) {
    .hint {
      display: none;
    }
  }
</style>
