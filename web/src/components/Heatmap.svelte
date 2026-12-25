<script lang="ts">
  import Tooltip from './Tooltip.svelte';
  import { labelStride } from '../lib/chart';
  import { display, toPixels } from '../lib/display.svelte';
  import { dateRange, monthDay, usd } from '../lib/format';
  import { priceRange, rampColor, toCells, type Cell } from '../lib/heatmap';
  import { distinctAscending } from '../lib/math';
  import type { Fare } from '../lib/types';

  let { fares }: { fares: Fare[] } = $props();

  const CELL_HEIGHT = 15;
  const MIN_CELL_WIDTH = 9;
  const CELL_INSET = 1;
  const LEFT = 30;
  const BOTTOM = 18;
  const LENGTH_LABEL_GAP = 5;
  const LENGTH_LABEL_BASELINE = 11;
  const DATE_LABEL_RISE = 5;
  const DATE_LABEL_WIDTH = 60;
  const TOOLTIP_OFFSET = { x: 14, y: 18 };
  const TOOLTIP_ROOM = 190;
  const RAMP = [
    'var(--heat-0)',
    'var(--heat-1)',
    'var(--heat-2)',
    'var(--heat-3)',
    'var(--heat-4)',
  ];
  const INITIAL_PIXEL_WIDTH = 600;

  let pixelWidth = $state(INITIAL_PIXEL_WIDTH);
  let hovered = $state<Cell | null>(null);

  const width = $derived(pixelWidth / display.scale);
  const cells = $derived(toCells(fares));
  const range = $derived(priceRange(fares));
  const departures = $derived([...new Set(fares.map((fare) => fare.depart_date))].sort());
  const lengths = $derived(distinctAscending(cells.map((cell) => cell.nights)));
  const cellWidth = $derived(
    Math.max(MIN_CELL_WIDTH, (width - LEFT) / Math.max(departures.length, 1)),
  );
  const height = $derived(lengths.length * CELL_HEIGHT + BOTTOM);
  const gridWidth = $derived(LEFT + departures.length * cellWidth);
  const stride = $derived(labelStride(DATE_LABEL_WIDTH, cellWidth));

  function cellX(cell: Cell): number {
    return LEFT + departures.indexOf(cell.fare.depart_date) * cellWidth;
  }

  function rowY(nights: number): number {
    return lengths.indexOf(nights) * CELL_HEIGHT;
  }
</script>

<div class="heatmap scroll" bind:clientWidth={pixelWidth}>
  <svg
    width={toPixels(gridWidth)}
    height={toPixels(height)}
    viewBox="0 0 {gridWidth} {height}"
    role="img"
    aria-label="price by departure and trip length"
  >
    {#each lengths as nights (nights)}
      <text
        x={LEFT - LENGTH_LABEL_GAP}
        y={rowY(nights) + LENGTH_LABEL_BASELINE}
        text-anchor="end"
        class="chart-text"
      >
        {nights}n
      </text>
    {/each}
    {#each departures as departure, position (departure)}
      {#if position % stride === 0}
        <text x={LEFT + position * cellWidth} y={height - DATE_LABEL_RISE} class="chart-text">
          {monthDay(departure)}
        </text>
      {/if}
    {/each}
    {#each cells as cell (cell.fare)}
      <rect
        x={cellX(cell) + CELL_INSET}
        y={rowY(cell.nights) + CELL_INSET}
        width={cellWidth - 2 * CELL_INSET}
        height={CELL_HEIGHT - 2 * CELL_INSET}
        fill={rampColor(cell.fare.price, range, RAMP)}
        role="presentation"
        onpointerenter={() => (hovered = cell)}
        onpointerleave={() => (hovered = null)}
      />
    {/each}
  </svg>
  {#if hovered}
    <Tooltip
      x={cellX(hovered) + TOOLTIP_OFFSET.x}
      top="{toPixels(rowY(hovered.nights) + TOOLTIP_OFFSET.y)}px"
      room={TOOLTIP_ROOM}
      chartWidth={width}
    >
      <div>{usd(hovered.fare.price)} <span class="dim">{hovered.nights} nights</span></div>
      <div class="dim">{dateRange(hovered.fare)}</div>
    </Tooltip>
  {/if}
  <div class="legend row dim">
    <span>{usd(range.high)}</span>
    {#each RAMP as step (step)}
      <span class="step" style:background={step}></span>
    {/each}
    <span>{usd(range.low)} cheapest</span>
  </div>
</div>

<style>
  .heatmap {
    position: relative;
    width: 100%;
  }
  .legend {
    gap: 2px;
    font-size: 0.769rem;
    margin-top: 0.308rem;
  }
  .legend span:first-child,
  .legend span:last-child {
    margin: 0 0.462rem;
  }
  .step {
    width: 1.385rem;
    height: 0.615rem;
  }
</style>
