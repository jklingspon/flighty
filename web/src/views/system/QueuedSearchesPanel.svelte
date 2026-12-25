<script lang="ts">
  import Panel from '../../components/Panel.svelte';
  import type { QueuedJobs } from '../../lib/types';

  let { jobs }: { jobs: QueuedJobs[] } = $props();
</script>

<Panel title="queued searches">
  {#each jobs as job (job.tag)}
    <div>{job.tag} <span class="dim">{job.queued}</span></div>
  {:else}
    <div class="dim">Queue empty.</div>
  {/each}
</Panel>
