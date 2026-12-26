<script lang="ts">
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { age, percentOrMissing } from '../../lib/format';
  import type { SystemData } from '../../lib/types';

  type Provider = SystemData['providers'][number];

  const COLUMNS = ['source', 'requests today', 'answered', 'average', 'last answer', 'state'];
  const NUMERIC_COLUMNS = ['requests today', 'answered', 'average', 'last answer'];

  let { data }: { data: SystemData } = $props();

  const note = $derived(
    `${data.arms_run.toLocaleString()} of ${data.arm_count.toLocaleString()} scan slices visited, ` +
      `travelpayouts ${data.travelpayouts_configured ? 'on' : 'has no token'}`,
  );

  function answeredShare(provider: Provider): number | null {
    return provider.probes ? provider.ok / provider.probes : null;
  }

  function stateLabel(provider: Provider): string {
    return provider.blocked_for_s ? `paused for ${provider.blocked_for_s}s` : 'ok';
  }
</script>

<Panel title="sources" {note}>
  <table>
    <thead><HeaderRow labels={COLUMNS} numeric={NUMERIC_COLUMNS} /></thead>
    <tbody>
      {#each data.providers as provider (provider.provider)}
        <tr>
          <td>{provider.provider}</td>
          <td class="num">{provider.probes.toLocaleString()}</td>
          <td class="num">{percentOrMissing(answeredShare(provider))}</td>
          <td class="num dim">{Math.round(provider.avg_ms)} ms</td>
          <td class={['num', { bad: provider.last_answer_at === null }]}>
            {provider.last_answer_at === null
              ? 'none today'
              : `${age(provider.last_answer_at)} ago`}
          </td>
          <td class={provider.blocked_for_s ? 'bad' : 'ok'}>{stateLabel(provider)}</td>
        </tr>
      {/each}
    </tbody>
  </table>
</Panel>
