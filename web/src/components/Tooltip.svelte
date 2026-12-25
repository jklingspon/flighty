<script lang="ts">
  import type { Snippet } from 'svelte';
  import { toPixels } from '../lib/display.svelte';

  let {
    x,
    top,
    room,
    chartWidth,
    children,
  }: { x: number; top: string; room: number; chartWidth: number; children: Snippet } = $props();

  const left = $derived(toPixels(Math.min(x, chartWidth - room)));
</script>

<div class="tooltip" style:left="{left}px" style:top>{@render children()}</div>
