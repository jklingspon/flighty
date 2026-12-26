<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { get } from '../../lib/api';
  import { dateRange, routeLabel, tripLabel, usd } from '../../lib/format';
  import { createQuery } from '../../lib/refresh.svelte';
  import type { GatewayTrip } from '../../lib/types';

  const COLUMNS = [
    'long flight',
    'city',
    'dates',
    'nights',
    'airline',
    'flight to the gateway',
    'best from home',
    'saving',
    'total',
    'book',
  ];
  const NUMERIC_COLUMNS = ['saving', 'total'];

  const trips = createQuery<GatewayTrip[]>([], () => get('gateway-trips'));
</script>

<Panel
  title="other gateways"
  note="two separate tickets, with a night at the gateway each way that is not in the total"
  error={trips.error}
>
  <table>
    <thead><HeaderRow labels={COLUMNS} numeric={NUMERIC_COLUMNS} /></thead>
    <tbody>
      {#each trips.value as trip (trip.destination)}
        <tr>
          <td>{routeLabel(trip.gateway, trip.destination)} {usd(trip.price)}</td>
          <td>{trip.city} <span class="dim">{trip.country}</span></td>
          <td>{dateRange(trip)}</td>
          <td>{tripLabel(trip.nights)}</td>
          <td>{trip.airline}</td>
          <td>
            {routeLabel(trip.leg.origin, trip.gateway)}
            {usd(trip.leg.price)}
            <span class="dim">{dateRange(trip.leg)}, {trip.leg.airline}</span>
          </td>
          <td>
            {trip.from_home.origin}
            {usd(trip.from_home.price)}
            <span class="dim">{dateRange(trip.from_home)}</span>
          </td>
          <td class="num">{usd(trip.saving)}</td>
          <td class="num accent">{usd(trip.total)}</td>
          <td>
            <ExternalLink href={trip.link}>long flight</ExternalLink>
            <ExternalLink href={trip.leg.link}>to the gateway</ExternalLink>
          </td>
        </tr>
      {:else}
        <tr>
          <td colspan="10" class="dim">
            No other gateway beats your home airports by $75 and 15% right now.
          </td>
        </tr>
      {/each}
    </tbody>
  </table>
</Panel>
