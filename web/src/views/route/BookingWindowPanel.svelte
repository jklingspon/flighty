<script lang="ts">
  import LineChart from '../../components/LineChart.svelte';
  import Panel from '../../components/Panel.svelte';
  import type { BandPoint, Series } from '../../lib/chart';
  import { percent } from '../../lib/format';
  import type { CurvePoint, Timing } from '../../lib/types';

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

  function leadLabel(leadDays: number): string {
    return `${leadDays}d`;
  }
</script>

<Panel title="booking window" note="model estimate for the cheapest current fare">
  {#if timing && points.length > 1}
    <div class="row signal">
      <span class={['tag', timing.signal.verdict === 'buy' ? 'ok' : 'notice']}>
        {timing.signal.verdict}
      </span>
      <span>{percent(timing.signal.probability)} chance of a 10% drop within 14 days</span>
      {#if timing.signal.measured_rate !== null}
        <span class="dim">
          in the backtest {percent(timing.signal.measured_rate)} of the
          {timing.signal.backtested} fares with this verdict fell 10% within 14 days
        </span>
      {/if}
      {#if timing.curve.best_window}
        <span class="dim">
          cheapest between {timing.curve.best_window.from_lead_days} and
          {timing.curve.best_window.to_lead_days} days before departure
        </span>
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
