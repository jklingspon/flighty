<script lang="ts">
  import Panel from '../../components/Panel.svelte';
  import { get, outcomeMessage, send } from '../../lib/api';
  import type { Settings } from '../../lib/types';
  import SettingInput from './SettingInput.svelte';
  import { SETTING_NOTES, settingSections } from './settings';

  let { onreport }: { onreport: (outcome: string) => void } = $props();

  let settings = $state<Settings>({});

  const sections = $derived(settingSections(Object.keys(settings)));

  function noteFor(key: string): string {
    return SETTING_NOTES[key] ?? key;
  }

  async function loadSettings(): Promise<void> {
    settings = await get<Settings>('settings');
  }

  async function saveSetting(key: string): Promise<void> {
    const saved = async () => {
      settings = await send<Settings>('PUT', 'settings', { [key]: settings[key] });
    };
    onreport(await outcomeMessage(saved, `saved ${key}`));
  }

  void loadSettings();
</script>

<Panel title="settings" note="each saves on change">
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
            <td class="dim">{key}</td>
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
