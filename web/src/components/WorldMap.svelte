<script lang="ts">
  import Tooltip from './Tooltip.svelte';
  import { display, toPixels } from '../lib/display.svelte';
  import { percentBelow, routeLabel, shortDate, usd } from '../lib/format';
  import { hrefTo } from '../lib/router.svelte';
  import type { Airport, RadarFare } from '../lib/types';
  import {
    dotRadius,
    fareDots,
    mapHeight,
    outlines,
    projectPlace,
    worldProjection,
    Z_LEGEND,
    zColor,
    type Dot,
  } from '../lib/worldMap';

  let { fares, origins }: { fares: RadarFare[]; origins: Airport[] } = $props();

  const ORIGIN_SIZE = 8;
  const TOOLTIP_OFFSET = { x: 12, y: 10 };
  const TOOLTIP_ROOM = 230;
  const INITIAL_PIXEL_WIDTH = 800;

  let pixelWidth = $state(INITIAL_PIXEL_WIDTH);
  let hovered = $state<Dot | null>(null);

  const width = $derived(pixelWidth / display.scale);
  const height = $derived(mapHeight(width));
  const projection = $derived(worldProjection(width, height));
  const shapes = $derived(outlines(projection));
  const dots = $derived(fareDots(fares, projection));
  const originPoints = $derived(origins.map((origin) => projectPlace(projection, origin)));
</script>

<div class="map" bind:clientWidth={pixelWidth}>
  <svg
    width={pixelWidth}
    height={toPixels(height)}
    viewBox="0 0 {width} {height}"
    role="img"
    aria-label="destinations by price against typical"
  >
    <path d={shapes.sphere} class="sphere" />
    <path d={shapes.graticule} class="graticule" />
    <path d={shapes.land} class="land" />
    {#each dots as dot (dot.fare.destination)}
      <a
        href={hrefTo('route', dot.fare.origin, dot.fare.destination)}
        aria-label={routeLabel(dot.fare.origin, dot.fare.destination)}
        tabindex="-1"
        onpointerenter={() => (hovered = dot)}
        onpointerleave={() => (hovered = null)}
      >
        <circle
          cx={dot.x}
          cy={dot.y}
          r={dotRadius(dot.fare.z)}
          fill={zColor(dot.fare.z)}
          class="dot"
        />
      </a>
    {/each}
    {#each originPoints as [x, y], position (position)}
      <rect
        x={x - ORIGIN_SIZE / 2}
        y={y - ORIGIN_SIZE / 2}
        width={ORIGIN_SIZE}
        height={ORIGIN_SIZE}
        class="origin"
      />
    {/each}
  </svg>
  {#if hovered}
    <Tooltip
      x={hovered.x + TOOLTIP_OFFSET.x}
      top="{toPixels(hovered.y + TOOLTIP_OFFSET.y)}px"
      room={TOOLTIP_ROOM}
      chartWidth={width}
    >
      <div>
        {hovered.fare.origin} to {hovered.fare.destination}
        <span class="dim">{hovered.fare.city}, {hovered.fare.country}</span>
      </div>
      <div>
        {usd(hovered.fare.price)}
        <span class="dim">typical {usd(hovered.fare.expected)}</span>
        {percentBelow(hovered.fare)}
      </div>
      <div class="dim">
        {shortDate(hovered.fare.depart_date)}
        {hovered.fare.return_date ? 'to ' + shortDate(hovered.fare.return_date) : 'one way'}
      </div>
    </Tooltip>
  {/if}
  <div class="legend row dim">
    {#each Z_LEGEND as step (step.label)}
      <span><span class="swatch" style:background={step.color}></span>{step.label}</span>
    {/each}
    <span><span class="swatch origin-swatch"></span>origin</span>
  </div>
</div>

<style>
  .map {
    position: relative;
    width: 100%;
  }
  svg {
    display: block;
  }
  .sphere {
    fill: var(--page);
    stroke: var(--rule);
  }
  .graticule {
    fill: none;
    stroke: var(--raised);
  }
  .land {
    fill: var(--land);
    stroke: var(--land-edge);
    stroke-width: 0.6;
  }
  .dot {
    stroke: var(--page);
    stroke-width: 1.5;
    cursor: pointer;
  }
  .dot:hover {
    stroke: var(--ink);
  }
  .origin {
    fill: var(--notice);
    stroke: var(--page);
    stroke-width: 1.5;
  }
  .legend {
    font-size: 0.769rem;
    gap: 1.077rem;
    margin-top: 0.308rem;
  }
  .swatch {
    display: inline-block;
    width: 0.615rem;
    height: 0.615rem;
    margin-right: 0.385rem;
    border-radius: 50%;
  }
  .origin-swatch {
    background: var(--notice);
    border-radius: 0;
  }
</style>
