<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { age, clockLabel, dateRange, flightSummary, usd } from '../../lib/format';
  import type { TrackedFlight } from '../../lib/types';

  const COLUMNS = [
    'flight',
    'dates',
    'leaves',
    'airline',
    'route',
    'first seen',
    'at',
    'lowest',
    'now',
    'change',
    'moves',
    'checked',
    '',
  ];
  const NUMERIC_COLUMNS = ['first seen', 'at', 'lowest', 'now', 'change', 'moves', 'checked'];

  let { flights }: { flights: TrackedFlight[] } = $props();

  function routing(flight: TrackedFlight): string {
    return flightSummary({ ...flight, flight_numbers: '', t_depart: '' });
  }

  function priceMove(flight: TrackedFlight): string {
    const move = flight.last_price - flight.first_price;
    if (move === 0) return 'same';
    return move < 0 ? `down ${usd(-move)}` : `up ${usd(move)}`;
  }

  function priceMoveTone(flight: TrackedFlight): string {
    if (flight.last_price < flight.first_price) return 'ok';
    return flight.last_price > flight.first_price ? 'notice' : 'dim';
  }
</script>

<Panel
  title="tracked flights"
  note="each flight number on each date, with its price when first seen and now"
>
  <table>
    <thead><HeaderRow labels={COLUMNS} numeric={NUMERIC_COLUMNS} /></thead>
    <tbody>
      {#each flights as flight (flight.id)}
        <tr>
          <td>{flight.flight_numbers}</td>
          <td>{dateRange(flight)}</td>
          <td>{clockLabel(flight.t_depart)}</td>
          <td>{flight.airline}</td>
          <td class="dim flight">{routing(flight)}</td>
          <td class="num dim">{age(flight.first_seen)}</td>
          <td class="num dim">{usd(flight.first_price)}</td>
          <td class="num dim">{usd(flight.low_price)}</td>
          <td class="num">{usd(flight.last_price)}</td>
          <td class={['num', priceMoveTone(flight)]}>{priceMove(flight)}</td>
          <td class="num dim">{flight.price_changes}</td>
          <td class="num dim">{age(flight.last_seen)}</td>
          <td><ExternalLink href={flight.link}>book</ExternalLink></td>
        </tr>
      {:else}
        <tr>
          <td colspan="13" class="dim">
            No flights logged yet. A flight appears after a live search of this route.
          </td>
        </tr>
      {/each}
    </tbody>
  </table>
</Panel>

<style>
  .flight {
    white-space: normal;
  }
</style>
