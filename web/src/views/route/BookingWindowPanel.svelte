<script lang="ts">
  import LineChart from '../../components/LineChart.svelte';
  import Panel from '../../components/Panel.svelte';
  import type { BandPoint, Series } from '../../lib/chart';
  import { percent } from '../../lib/format';
  import type { BestWindow, CurvePoint, Timing } from '../../lib/types';

  const TYPICAL_COLOR = 'var(--series-rt)';

  let { timing }: { timing: Timing | undefined } = $props();

  const points = $derived(timing?.curve.points ?? []);
  const typical = $derived<Series>({
    name: 'typical',
    color: TYPICAL_COLOR,
    points: points.map((point) => ({ x: point.lead_days, y: point.typical })),
  });
  const band = $derived(points.map(toBandPoint));

  function toBandPoint(point: CurvePoint): BandPoint {
    return { x: point.lead_days, low: point.low, high: point.high };
  }

  function windowLabel({ from_lead_days: first, to_lead_days: last }: BestWindow): string {
    const days = first === last ? `about ${first}` : `between ${first} and ${last}`;
    return `cheapest ${days} days before departure`;
  }

  function leadLabel(leadDays: number): string {
    return `${leadDays}d`;
  }
</script>

<Panel title="booking window" note="model estimate for the cheapest current fare">
  {#if timing && points.length > 1}
    <div class="row signal">
      {#if timing.signal}
        <span class={['tag', timing.signal.verdict === 'buy' ? 'ok' : 'notice']}>
          {timing.signal.verdict}
        </span>
        <span>
          {percent(timing.signal.drop_rate)} of {timing.signal.backtested} similar fares fell 10% within
          14 days
        </span>
      {:else}
        <span class="dim">too few similar fares to say whether to wait</span>
      {/if}
      {#if timing.curve.best_window}
        <span class="dim">{windowLabel(timing.curve.best_window)}</span>
      {/if}
    </div>
    <LineChart
      series={[typical]}
      {band}
      label="typical price by days before departure"
      xFormat={leadLabel}
      reversed
    />
  {:else}
    <div class="dim">
      No timing estimate yet. The model is shown once it has about 3,000 price points and predicts
      held-out prices better than the route's typical price alone. The System view reports its
      current error.
    </div>
  {/if}
</Panel>

<style>
  .signal {
    margin-bottom: 0.5rem;
  }
</style>
