<script lang="ts">
  import { untrack } from 'svelte';
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { get, loadFailure } from '../../lib/api';
  import { createAttempt } from '../../lib/attempt.svelte';
  import { ListEditor } from '../../lib/listEditor';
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
  let offeredOrigins = '';
  let draft = $state(emptyRule());

  const loading = createAttempt(loadFailure);
  const editor = new ListEditor('rules', acceptRules, (outcome) => onreport(outcome));

  function emptyRule(): WatchRuleDraft {
    return {
      id: null,
      name: '',
      origins: offeredOrigins,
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

  function acceptRules(stored: StoredWatchRule[]): void {
    rules = stored.map((rule) => ({ ...rule, enabled: Boolean(rule.enabled) }));
  }

  function foundLabel(rule: WatchRule): string {
    return rule.matches ? `${rule.matches} from $${Math.round(rule.best ?? 0)}` : 'none yet';
  }

  function loadRules(): Promise<boolean> {
    return loading.run(async () => {
      acceptRules(await get<StoredWatchRule[]>('rules'));
    });
  }

  async function addRule(): Promise<void> {
    const isAdded = await editor.add(draft);
    if (isAdded) draft = emptyRule();
  }

  function offerOrigins(origins: string): void {
    const isLeftAsOffered = draft.origins === offeredOrigins;
    if (isLeftAsOffered) draft.origins = origins;
    offeredOrigins = origins;
  }

  $effect(() => {
    const origins = defaultOrigins;
    untrack(() => offerOrigins(origins));
  });

  void loadRules();
</script>

<Panel
  title="trips to watch"
  note="alerts when a confirmed fare is at or under the price, and searches its dates on its own"
  error={loading.failure || editor.failure}
>
  <table>
    <thead><HeaderRow labels={COLUMNS} /></thead>
    <tbody>
      {#each rules as rule, position (rule.id)}
        <tr>
          <WatchRuleFields bind:rule={rules[position]} onchange={() => editor.save(rule)} />
          <td class="dim">{foundLabel(rule)}</td>
          <td><button class="warn" onclick={() => editor.remove(rule)}>remove</button></td>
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
