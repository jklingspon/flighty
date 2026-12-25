<script lang="ts">
  import Stat from '../../components/Stat.svelte';
  import { age } from '../../lib/format';
  import { shareOf } from '../../lib/math';
  import type { SystemData } from '../../lib/types';

  let { data }: { data: SystemData } = $props();
</script>

<div class="row stats">
  {#each data.providers as provider (provider.provider)}
    <Stat
      label="{provider.provider} requests"
      value={provider.probes}
      share={shareOf(provider.ok, provider.probes)}
    />
    <Stat label="{provider.provider} avg ms" value={Math.round(provider.avg_ms)} />
    <Stat
      label="{provider.provider} state"
      value={provider.blocked_for_s ? `backoff ${provider.blocked_for_s}s` : 'ok'}
      tone={provider.blocked_for_s ? 'bad' : 'ok'}
    />
    <Stat
      label="{provider.provider} last answer"
      value={provider.last_answer_at === null ? 'none today' : age(provider.last_answer_at)}
      tone={provider.last_answer_at === null ? 'bad' : ''}
    />
  {/each}
  <Stat label="scan slices" value={data.arm_count.toLocaleString()} />
  <Stat
    label="slices visited"
    value={data.arms_run.toLocaleString()}
    share={shareOf(data.arms_run, data.arm_count)}
  />
  <Stat
    label="travelpayouts"
    value={data.travelpayouts_configured ? 'on' : 'no token'}
    tone={data.travelpayouts_configured ? 'ok' : 'notice'}
  />
</div>
