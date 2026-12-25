<script lang="ts">
  import type { Snippet } from 'svelte';

  let { label, children }: { label: string; children: Snippet } = $props();
</script>

<span class="group" role="group" aria-label={label}>{@render children()}</span>

<style>
  .group {
    display: flex;
    gap: inherit;
  }
</style>
