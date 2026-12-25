<script lang="ts">
  import PriceAxis from './PriceAxis.svelte';
  import Tooltip from './Tooltip.svelte';
  import { labelStride, niceTicks, slotWidth, verticalScale, type Bar } from '../lib/chart';
  import { display, toPixels } from '../lib/display.svelte';
  import { usd } from '../lib/format';
  import { clamp } from '../lib/math';

  let { bars, label }: { bars: Bar[]; label: string } = $props();

  const HEIGHT = 150;
  const MARGIN = { top: 8, right: 8, bottom: 18, left: 46 };
  const TICK_COUNT = 3;
  const MIN_BAR_WIDTH = 2;
  const MAX_BAR_WIDTH = 22;
  const BAR_GAP = 2;
  const LABEL_WIDTH = 36;
  const LABEL_BASELINE = HEIGHT - 5;
  const TOOLTIP_OFFSET = 16;
  const TOOLTIP_ROOM = 200;
  const TOOLTIP_TOP = '0.5rem';
  const INITIAL_PIXEL_WIDTH = 600;

  let pixelWidth = $state(INITIAL_PIXEL_WIDTH);
  let hoveredPosition = $state<number | null>(null);

  const width = $derived(pixelWidth / display.scale);
  const frame = $derived({ width, height: HEIGHT, margin: MARGIN });
  const highest = $derived(Math.max(...bars.map((bar) => bar.value), 1));
  const ticks = $derived(niceTicks(0, highest, TICK_COUNT));
  const scaleY = $derived(verticalScale([0, highest], frame));
  const slot = $derived(slotWidth(bars.length, frame));
  const barWidth = $derived(clamp(slot - BAR_GAP, MIN_BAR_WIDTH, MAX_BAR_WIDTH));
  const stride = $derived(labelStride(LABEL_WIDTH, slot));
  const hoveredBar = $derived(hoveredPosition === null ? null : bars[hoveredPosition]);

  function barX(position: number): number {
    return MARGIN.left + position * slot + (slot - barWidth) / 2;
  }
</script>

<div class="chart" bind:clientWidth={pixelWidth}>
  <svg
    width={pixelWidth}
    height={toPixels(HEIGHT)}
    viewBox="0 0 {width} {HEIGHT}"
    role="img"
    aria-label={label}
  >
    <PriceAxis {ticks} {scaleY} left={MARGIN.left} right={width - MARGIN.right} />
    {#each bars as bar, position (position)}
      <rect
        x={barX(position)}
        y={scaleY(bar.value)}
        width={barWidth}
        height={scaleY(0) - scaleY(bar.value)}
        class={['bar', { emphasised: bar.emphasised }]}
        role="presentation"
        onpointerenter={() => (hoveredPosition = position)}
        onpointerleave={() => (hoveredPosition = null)}
      />
      {#if position % stride === 0}
        <text
          x={barX(position) + barWidth / 2}
          y={LABEL_BASELINE}
          text-anchor="middle"
          class="chart-text"
        >
          {bar.label}
        </text>
      {/if}
    {/each}
  </svg>
  {#if hoveredBar && hoveredPosition !== null}
    <Tooltip
      x={barX(hoveredPosition) + TOOLTIP_OFFSET}
      top={TOOLTIP_TOP}
      room={TOOLTIP_ROOM}
      chartWidth={width}
    >
      <div>{usd(hoveredBar.value)} <span class="dim">{hoveredBar.label}</span></div>
      <div class="dim">{hoveredBar.detail}</div>
    </Tooltip>
  {/if}
</div>

<style>
  .chart {
    position: relative;
    width: 100%;
  }
  svg {
    display: block;
  }
  .bar {
    fill: var(--faint);
  }
  .bar.emphasised {
    fill: var(--series-rt);
  }
</style>
