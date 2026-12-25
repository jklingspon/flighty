<script lang="ts">
  import FailureNote from '../../components/FailureNote.svelte';
  import Panel from '../../components/Panel.svelte';
  import { get, loadFailure, send } from '../../lib/api';
  import { createAttempt } from '../../lib/attempt.svelte';
  import type { Settings } from '../../lib/types';
  import SettingInput from './SettingInput.svelte';
  import { SETTING_NOTES, settingSections } from './settings';

  let { onreport }: { onreport: (outcome: string) => void } = $props();

  let settings = $state<Settings>({});
  let rejectedKey = $state('');

  const loading = createAttempt(loadFailure);
  const saving = createAttempt();

  const sections = $derived(settingSections(Object.keys(settings)));

  function noteFor(key: string): string {
    return SETTING_NOTES[key] ?? key;
  }

  function loadSettings(): Promise<boolean> {
    return loading.run(async () => {
      settings = await get<Settings>('settings');
    });
  }

  async function saveSetting(key: string): Promise<void> {
    const isSaved = await saving.run(async () => {
      settings = await send<Settings>('PUT', 'settings', { [key]: settings[key] });
    });
    rejectedKey = isSaved ? '' : key;
    onreport(isSaved ? `saved ${key}` : '');
  }

  void loadSettings();
</script>

<Panel title="settings" note="each saves on change" error={loading.failure}>
  <table>
    {#each sections as section (section.title)}
      <tbody>
        <tr class="section"><td colspan="3">{section.title}</td></tr>
        {#each section.keys as key (key)}
          <tr>
            <td>{noteFor(key)}</td>
            <td>
              <SettingInput
                bind:value={settings[key]}
                label={noteFor(key)}
                onchange={() => saveSetting(key)}
              />
            </td>
            <td class="dim">
              {key}
              {#if key === rejectedKey}<FailureNote message={saving.failure} />{/if}
            </td>
          </tr>
        {/each}
      </tbody>
    {/each}
  </table>
</Panel>

<style>
  .section td {
    color: var(--accent);
    padding-top: 0.8rem;
    border-bottom: 1px solid var(--rule);
  }
</style>
