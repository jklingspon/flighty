<script lang="ts">
  import { untrack } from 'svelte';
  import { get, loadFailure, send } from '../lib/api';
  import { createAttempt } from '../lib/attempt.svelte';
  import { isoDaysFromNow } from '../lib/dates';
  import { isEnabledOrigin } from '../lib/groups';
  import { trackPulse } from '../lib/live.svelte';
  import type { ChainPlan, ChainSolution, Group } from '../lib/types';
  import ChainBuilderPanel from './chains/ChainBuilderPanel.svelte';
  import ItinerariesPanel from './chains/ItinerariesPanel.svelte';

  const WINDOW_START_DAYS = 45;
  const WINDOW_LENGTH_DAYS = 28;
  const FALLBACK_HOME = 'LAX';

  let plan = $state<ChainPlan>({
    home: '',
    stops: [
      { spec: 'SEA', min_nights: 2, max_nights: 4 },
      { spec: 'YVR', min_nights: 2, max_nights: 4 },
    ],
    start: isoDaysFromNow(WINDOW_START_DAYS),
    end: isoDaysFromNow(WINDOW_START_DAYS + WINDOW_LENGTH_DAYS),
  });
  let solution = $state<ChainSolution | null>(null);
  let message = $state('');

  const loading = createAttempt(loadFailure);
  const solving = createAttempt();
  const failure = $derived(loading.failure || solving.failure);

  function loadHome(): Promise<boolean> {
    return loading.run(async () => {
      const groups = await get<Group[]>('groups');
      const firstOrigin = groups.find(isEnabledOrigin);
      plan.home = firstOrigin?.spec ?? FALLBACK_HOME;
      await requestSolution();
    });
  }

  async function requestSolution(): Promise<void> {
    solution = await send<ChainSolution>('POST', 'chains/solve', plan);
  }

  function solve(): Promise<boolean> {
    message = '';
    return solving.run(requestSolution);
  }

  function scan(): Promise<boolean> {
    message = '';
    return solving.run(async () => {
      const result = await send<{ queued: number }>('POST', 'chains/scan', plan);
      await requestSolution();
      message = `${result.queued} one-way searches queued`;
    });
  }

  function hasPendingSearches(): boolean {
    return Boolean(solution?.progress.queued);
  }

  $effect(() => {
    trackPulse('jobPulse');
    if (untrack(hasPendingSearches)) void solve();
  });

  void loadHome();
</script>

<div class="layout">
  <ChainBuilderPanel bind:plan {message} {failure} onsolve={solve} onscan={scan} />
  <ItinerariesPanel {solution} />
</div>

<style>
  .layout {
    display: grid;
    grid-template-columns: minmax(0, 0.6fr) minmax(0, 1fr);
    gap: calc(1.6 * var(--gap));
    height: 100%;
  }
  @media (max-width: 1100px) {
    .layout {
      grid-template-columns: minmax(0, 1fr);
      height: auto;
    }
  }
</style>
