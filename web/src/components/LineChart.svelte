<script lang="ts">
  import PriceAxis from './PriceAxis.svelte';
  import Tooltip from './Tooltip.svelte';
  import {
    bandPath,
    horizontalScale,
    linePath,
    nearestValue,
    niceTicks,
    paddedDomain,
    spacedTicks,
    valuesAt,
    verticalScale,
    xValuesOf,
    yValuesOf,
    type BandPoint,
    type Series,
  } from '../lib/chart';
  import { display, toPixels } from '../lib/display.svelte';
  import { usd } from '../lib/format';

  type ChartPointerEvent = PointerEvent & { currentTarget: SVGSVGElement };

  let {
    series,
    label,
    band = [],
    xFormat,
    reversed = false,
  }: {
    series: Series[];
    label: string;
    band?: BandPoint[];
    xFormat: (x: number) => string;
    reversed?: boolean;
  } = $props();

  const HEIGHT = 190;
  const MARGIN = { top: 8, right: 14, bottom: 20, left: 46 };
  const Y_PADDING_SHARE = 0.08;
  const X_TICK_COUNT = 6;
  const Y_TICK_COUNT = 4;
  const X_LABEL_BASELINE = HEIGHT - 6;
  const MARKER_RADIUS = 4;
  const TOOLTIP_OFFSET = 10;
  const TOOLTIP_ROOM = 130;
  const TOOLTIP_TOP = '1.4rem';
  const INITIAL_PIXEL_WIDTH = 600;

  let pixelWidth = $state(INITIAL_PIXEL_WIDTH);
  let hoverX = $state<number | null>(null);

  const width = $derived(pixelWidth / display.scale);
  const frame = $derived({ width, height: HEIGHT, margin: MARGIN });
  const xValues = $derived(xValuesOf(series, band));
  const yDomain = $derived(paddedDomain(yValuesOf(series, band), Y_PADDING_SHARE));
  const scaleX = $derived(horizontalScale(xValues, frame, reversed));
  const scaleY = $derived(verticalScale(yDomain, frame));
  const scales = $derived({ x: scaleX, y: scaleY });
  const xTicks = $derived(spacedTicks(xValues, X_TICK_COUNT));
  const yTicks = $derived(niceTicks(yDomain[0], yDomain[1], Y_TICK_COUNT));
  const hovered = $derived(hoverX === null ? [] : valuesAt(series, hoverX));

  function onMove(event: ChartPointerEvent): void {
    const bounds = event.currentTarget.getBoundingClientRect();
    hoverX = nearestValue(xValues, scaleX, (event.clientX - bounds.left) / display.scale);
  }
</script>

<div class="chart" bind:clientWidth={pixelWidth}>
  {#if series.length > 1}
    <div class="legend row">
      {#each series as line (line.name)}
        <span><span class="swatch" style:background={line.color}></span>{line.name}</span>
      {/each}
    </div>
  {/if}
  <svg
    width={pixelWidth}
    height={toPixels(HEIGHT)}
    viewBox="0 0 {width} {HEIGHT}"
    role="img"
    aria-label={label}
    onpointermove={onMove}
    onpointerleave={() => (hoverX = null)}
  >
    <PriceAxis ticks={yTicks} {scaleY} left={MARGIN.left} right={width - MARGIN.right} />
    {#each xTicks as tick (tick)}
      <text x={scaleX(tick)} y={X_LABEL_BASELINE} text-anchor="middle" class="chart-text">
        {xFormat(tick)}
      </text>
    {/each}
    <path d={bandPath(band, scales)} class="band" />
    {#each series as line (line.name)}
      <path d={linePath(line.points, scales)} fill="none" stroke={line.color} stroke-width="2" />
      {#if line.points.length === 1}
        <circle
          cx={scaleX(line.points[0].x)}
          cy={scaleY(line.points[0].y)}
          r={MARKER_RADIUS}
          fill={line.color}
        />
      {/if}
    {/each}
    {#if hoverX !== null}
      <line
        x1={scaleX(hoverX)}
        x2={scaleX(hoverX)}
        y1={MARGIN.top}
        y2={HEIGHT - MARGIN.bottom}
        class="cross"
      />
      {#each hovered as value (value.name)}
        <circle
          cx={scaleX(hoverX)}
          cy={scaleY(value.y)}
          r={MARKER_RADIUS}
          fill={value.color}
          stroke="var(--page)"
          stroke-width="2"
        />
      {/each}
    {/if}
  </svg>
  {#if hoverX !== null && hovered.length}
    <Tooltip
      x={scaleX(hoverX) + TOOLTIP_OFFSET}
      top={TOOLTIP_TOP}
      room={TOOLTIP_ROOM}
      chartWidth={width}
    >
      <div class="dim">{xFormat(hoverX)}</div>
      {#each hovered as value (value.name)}
        <div>
          <span class="swatch" style:background={value.color}></span>{value.name}
          {usd(value.y)}
        </div>
      {/each}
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
  .cross {
    stroke: var(--rule-strong);
  }
  .band {
    fill: var(--series-rt);
    opacity: 0.16;
  }
  .legend {
    font-size: 0.769rem;
    color: var(--dim);
    gap: 1.077rem;
  }
  .swatch {
    display: inline-block;
    width: 0.615rem;
    height: 0.615rem;
    margin-right: 0.385rem;
  }
</style>
