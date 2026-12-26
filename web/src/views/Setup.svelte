<script lang="ts">
  import FailureNote from '../components/FailureNote.svelte';
  import { get, loadFailure } from '../lib/api';
  import { createAttempt } from '../lib/attempt.svelte';
  import type { Group } from '../lib/types';
  import BookingsPanel from './setup/BookingsPanel.svelte';
  import PlacesPanel from './setup/PlacesPanel.svelte';
  import SettingsPanel from './setup/SettingsPanel.svelte';
  import WatchRulesPanel from './setup/WatchRulesPanel.svelte';

  let groups = $state<Group[]>([]);
  let message = $state('');

  const defaultOrigins = $derived(groups.find((group) => group.role === 'origin')?.spec ?? '');

  const loading = createAttempt(loadFailure);

  function loadGroups(): Promise<boolean> {
    return loading.run(async () => {
      groups = await get<Group[]>('groups');
    });
  }

  function report(outcome: string): void {
    message = outcome;
  }

  void loadGroups();
</script>

<div class="layout">
  <p class="guide">
    <span class="dim">
      Changes save as you leave a field. Places take airport codes, cities, countries or continents,
      separated by commas.
    </span>
    <span class="notice" role="status">{message}</span>
    <FailureNote message={loading.failure} />
  </p>
  <PlacesPanel
    role="origin"
    title="flying from"
    note="airports you can leave from"
    example="SAN, LAX"
    bind:groups
    onreport={report}
  />
  <PlacesPanel
    role="destination"
    title="want to go"
    note="places searched more often than the rest of the world"
    example="Tokyo, Iceland or HNL, OGG"
    bind:groups
    onreport={report}
  />
  <WatchRulesPanel {defaultOrigins} onreport={report} />
  <BookingsPanel onreport={report} />
  <SettingsPanel onreport={report} />
</div>

<style>
  .layout {
    display: flex;
    flex-direction: column;
    gap: var(--gap);
  }
  .guide {
    margin: 0.2rem 0 0;
    display: flex;
    gap: 2ch;
    flex-wrap: wrap;
  }
</style>
