<script lang="ts">
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { get, outcomeMessage, send } from '../../lib/api';
  import type { StoredWatchRule, WatchRule, WatchRuleDraft } from '../../lib/types';
  import WatchRuleFields from './WatchRuleFields.svelte';

  const COLUMNS = [
    'name',
    'from',
    'to',
    'trip',
    'leaving between (blank is any)',
    'nights',
    'alert under',
    'max stops',
    'on',
    'found',
    '',
  ];

  let {
    defaultOrigins,
    onreport,
  }: { defaultOrigins: string; onreport: (outcome: string) => void } = $props();

  let rules = $state<WatchRule[]>([]);
  let draft = $state(emptyRule());

  function emptyRule(): WatchRuleDraft {
    return {
      id: null,
      name: '',
      origins: defaultOrigins,
      destinations: '',
      trip: 'rt',
      depart_from: '',
      depart_to: '',
      min_nights: 0,
      max_nights: 365,
      max_price: 600,
      max_stops: 1,
      enabled: true,
    };
  }

  function withFlags(stored: StoredWatchRule[]): WatchRule[] {
    return stored.map((rule) => ({ ...rule, enabled: Boolean(rule.enabled) }));
  }

  function foundLabel(rule: WatchRule): string {
    return rule.matches ? `${rule.matches} from $${Math.round(rule.best ?? 0)}` : 'none yet';
  }

  async function loadRules(): Promise<void> {
    rules = withFlags(await get<StoredWatchRule[]>('rules'));
  }

  async function addRule(): Promise<void> {
    const added = async () => {
      rules = withFlags(await send<StoredWatchRule[]>('POST', 'rules', draft));
      draft = emptyRule();
    };
    onreport(await outcomeMessage(added, `saved ${draft.name}`));
  }

  async function saveRule(rule: WatchRule): Promise<void> {
    const saved = async () => {
      rules = withFlags(await send<StoredWatchRule[]>('PUT', `rules/${rule.id}`, rule));
    };
    onreport(await outcomeMessage(saved, `saved ${rule.name}`));
  }

  async function removeRule(rule: WatchRule): Promise<void> {
    const removed = async () => {
      rules = withFlags(await send<StoredWatchRule[]>('DELETE', `rules/${rule.id}`));
    };
    onreport(await outcomeMessage(removed, `removed ${rule.name}`));
  }

  $effect(() => {
    draft.origins = defaultOrigins;
  });

  void loadRules();
</script>

<Panel
  title="trips to watch"
  note="alerts when a confirmed fare is at or under the price, and searches its dates on its own"
>
  <table>
    <thead><HeaderRow labels={COLUMNS} /></thead>
    <tbody>
      {#each rules as rule, position (rule.id)}
        <tr>
          <WatchRuleFields bind:rule={rules[position]} onchange={() => saveRule(rule)} />
          <td class="dim">{foundLabel(rule)}</td>
          <td><button class="warn" onclick={() => removeRule(rule)}>remove</button></td>
        </tr>
      {/each}
      <tr class="draft">
        <WatchRuleFields bind:rule={draft} />
        <td class="dim">new trip</td>
        <td><button class="active" onclick={addRule}>add</button></td>
      </tr>
    </tbody>
  </table>
</Panel>

<style>
  .draft :global(td) {
    border-bottom: none;
    padding-top: 0.5rem;
  }
</style>
