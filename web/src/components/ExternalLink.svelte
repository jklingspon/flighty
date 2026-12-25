<script lang="ts">
  import type { Snippet } from 'svelte';

  let {
    href,
    class: tone,
    muted = false,
    children,
  }: { href: string; class?: string; muted?: boolean; children: Snippet } = $props();
</script>

<a {href} class={[tone, { muted }]} target="_blank" rel="noreferrer">{@render children()}</a>

<style>
  .muted {
    color: var(--dim);
  }
</style>
