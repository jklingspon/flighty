<script lang="ts">
  import type { Snippet } from 'svelte';
  import { usd } from '../../lib/format';

  let {
    price,
    tone,
    title,
    children,
  }: { price?: number; tone?: string; title?: string; children: Snippet } = $props();
</script>

<div class="entry" {title}>
  {#if price !== undefined}<span class={['price', tone]}>{usd(price)}</span>{/if}
  {@render children()}
</div>

<style>
  .entry {
    padding: 0.3rem 0;
    border-bottom: 1px solid var(--rule);
  }
  .price {
    font-weight: 700;
  }
</style>
