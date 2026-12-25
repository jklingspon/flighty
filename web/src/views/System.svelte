<script lang="ts">
  import { onMount } from 'svelte';
  import { get } from '../lib/api';
  import { refreshEvery } from '../lib/refresh.svelte';
  import type { Recall, SystemData } from '../lib/types';
  import ModelsPanel from './system/ModelsPanel.svelte';
  import ProductiveSlicesPanel from './system/ProductiveSlicesPanel.svelte';
  import QueuedSearchesPanel from './system/QueuedSearchesPanel.svelte';
  import RecallPanel from './system/RecallPanel.svelte';
  import RecentRequestsPanel from './system/RecentRequestsPanel.svelte';
  import SourceAccuracyPanel from './system/SourceAccuracyPanel.svelte';
  import SystemStats from './system/SystemStats.svelte';

  const REFRESH_MS = 10000;

  let data = $state<SystemData | null>(null);
  let recall = $state<Recall>({ rows: [], summary: {} });

  async function load(): Promise<void> {
    data = await get<SystemData>('system');
    recall = await get<Recall>('recall');
  }

  onMount(() => refreshEvery(REFRESH_MS, () => void load()));
</script>

{#if data}
  <div class="layout">
    <SystemStats {data} />
    <div class="grid columns">
      <RecentRequestsPanel probes={data.recent} />
      <div class="grid">
        <ProductiveSlicesPanel arms={data.arms} />
        <SourceAccuracyPanel audit={data.audit} />
        <RecallPanel {recall} />
        <QueuedSearchesPanel jobs={data.jobs} />
        <ModelsPanel models={data.models} priors={data.priors} />
      </div>
    </div>
  </div>
{/if}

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
