<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { get } from '../../lib/api';
  import { dateRange, routeLabel, usd } from '../../lib/format';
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
  ];
  const NUMERIC_COLUMNS = ['nights', 'saving', 'total'];

  const trips = createQuery<GatewayTrip[]>([], () => get('gateway-trips'));
</script>

<Panel
  title="other gateways"
  note="two tickets, leaving a day early and coming home a day late, hotels not in the total"
  error={trips.error}
>
  <table>
    <thead><HeaderRow labels={COLUMNS} numeric={NUMERIC_COLUMNS} /></thead>
    <tbody>
      {#each trips.value as trip (trip.destination)}
        <tr>
          <td>
            <ExternalLink href={trip.link}>
              {routeLabel(trip.gateway, trip.destination)}
              {usd(trip.price)}
            </ExternalLink>
          </td>
          <td>{trip.city} <span class="dim">{trip.country}</span></td>
          <td>{dateRange(trip)}</td>
          <td class="num">{trip.nights}</td>
          <td>{trip.airline}</td>
          <td>
            <ExternalLink href={trip.leg.link}>
              {routeLabel(trip.leg.origin, trip.gateway)}
              {usd(trip.leg.price)}
            </ExternalLink>
            <span class="dim">{trip.leg.airline}</span>
          </td>
          <td>
            {trip.from_home.origin}
            {usd(trip.from_home.price)}
            <span class="dim">{dateRange(trip.from_home)}</span>
          </td>
          <td class="num">{usd(trip.saving)}</td>
          <td class="num accent">{usd(trip.total)}</td>
        </tr>
      {:else}
        <tr>
          <td colspan="9" class="dim">
            No other gateway beats your home airports by $75 and 15% right now.
          </td>
        </tr>
      {/each}
    </tbody>
  </table>
</Panel>
