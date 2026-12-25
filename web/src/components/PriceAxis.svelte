<svelte:options namespace="svg" />

<script lang="ts">
  import { usd } from '../lib/format';

  const LABEL_GAP = 6;
  const LABEL_BASELINE_SHIFT = 3;

  let {
    ticks,
    scaleY,
    left,
    right,
  }: { ticks: number[]; scaleY: (price: number) => number; left: number; right: number } = $props();
</script>

{#each ticks as tick (tick)}
  <line x1={left} x2={right} y1={scaleY(tick)} y2={scaleY(tick)} />
  <text
    x={left - LABEL_GAP}
    y={scaleY(tick) + LABEL_BASELINE_SHIFT}
    text-anchor="end"
    class="chart-text"
  >
    {usd(tick)}
  </text>
{/each}

<style>
  line {
    stroke: var(--rule);
  }
</style>
