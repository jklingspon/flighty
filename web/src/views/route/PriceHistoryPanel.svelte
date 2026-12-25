<script lang="ts">
  import LineChart from '../../components/LineChart.svelte';
  import Panel from '../../components/Panel.svelte';
  import type { Series } from '../../lib/chart';
  import { epochDaysOf, isoDateOnDay, secondsToDays } from '../../lib/dates';
  import { monthDay, shortDate, tripKindName } from '../../lib/format';
  import type { HistoryDay, TripHistory, TripKind } from '../../lib/types';

  const KIND_COLORS: Record<TripKind, string> = {
    rt: 'var(--series-rt)',
    ow: 'var(--series-ow)',
  };
  const TRIP_COLOR = 'var(--series-trip)';

  let { history, tripHistory }: { history: HistoryDay[]; tripHistory: TripHistory | null } =
    $props();

  const series = $derived([...scanSeries(), ...googleSeries()]);

  function lowestPerDay(kind: TripKind): Series {
    const days = history.filter((row) => row.kind === kind);
    const points = days.map((row) => ({ x: epochDaysOf(row.day), y: row.low }));
    return { name: tripKindName(kind), color: KIND_COLORS[kind], points };
  }

  function scanSeries(): Series[] {
    const perKind = [lowestPerDay('rt'), lowestPerDay('ow')];
    return perKind.filter((line) => line.points.length);
  }

  function googleSeries(): Series[] {
    if (!tripHistory) return [];
    const { fare, points } = tripHistory;
    const trip = `${shortDate(fare.depart_date)} ${fare.return_date ? 'return' : 'one way'}`;
    return [
      {
        name: `${trip} trip, per Google`,
        color: TRIP_COLOR,
        points: points.map((point) => ({ x: secondsToDays(point.at), y: point.price })),
      },
    ];
  }

  function dayLabel(epochDays: number): string {
    return monthDay(isoDateOnDay(epochDays));
  }
</script>

<Panel
  title="price history"
  note="lowest price seen per scan day, and Google's 60-day record of the cheapest trip"
>
  {#if series.length}
    <LineChart {series} label="lowest price by day" xFormat={dayLabel} />
  {:else}
    <div class="dim">No observations yet.</div>
  {/if}
</Panel>
