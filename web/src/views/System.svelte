<script lang="ts">
  import { onMount } from 'svelte';
  import FailureNote from '../components/FailureNote.svelte';
  import { get, loadFailure } from '../lib/api';
  import { createAttempt } from '../lib/attempt.svelte';
  import { refreshEvery } from '../lib/refresh.svelte';
  import type { Recall, SystemData } from '../lib/types';
  import DealOutcomesPanel from './system/DealOutcomesPanel.svelte';
  import ModelsPanel from './system/ModelsPanel.svelte';
  import ProductiveSlicesPanel from './system/ProductiveSlicesPanel.svelte';
  import QueuedSearchesPanel from './system/QueuedSearchesPanel.svelte';
  import RecallPanel from './system/RecallPanel.svelte';
  import RecentRequestsPanel from './system/RecentRequestsPanel.svelte';
  import SourceAccuracyPanel from './system/SourceAccuracyPanel.svelte';
  import SourcesPanel from './system/SourcesPanel.svelte';

  const REFRESH_MS = 10000;

  let data = $state<SystemData | null>(null);
  let recall = $state<Recall>({ rows: [], summary: {}, causes: {} });

  const loading = createAttempt(loadFailure);

  function load(): Promise<boolean> {
    return loading.run(async () => {
      [data, recall] = await Promise.all([get<SystemData>('system'), get<Recall>('recall')]);
    });
  }

  onMount(() => refreshEvery(REFRESH_MS, () => void load()));
</script>

<div class="layout">
  <FailureNote message={loading.failure} />
  {#if data}
    <div class="grid columns">
      <div class="grid">
        <SourcesPanel {data} />
        <RecentRequestsPanel probes={data.recent} />
      </div>
      <div class="grid">
        <ProductiveSlicesPanel arms={data.arms} />
        <SourceAccuracyPanel audit={data.audit} />
        <DealOutcomesPanel outcomes={data.deal_outcomes} />
        <RecallPanel {recall} />
        <QueuedSearchesPanel jobs={data.jobs} />
        <ModelsPanel models={data.models} priors={data.priors} />
      </div>
    </div>
  {/if}
</div>

<style>
  .layout {
    display: flex;
    flex-direction: column;
    gap: var(--gap);
  }
  .columns {
    grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr);
    align-items: start;
  }
  @media (max-width: 1100px) {
    .columns {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
