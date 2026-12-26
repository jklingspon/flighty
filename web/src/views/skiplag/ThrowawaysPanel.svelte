<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { get } from '../../lib/api';
  import { age, flightSummary, routeLabel, shortDate, usd } from '../../lib/format';
  import { createQuery } from '../../lib/refresh.svelte';
  import type { Throwaway } from '../../lib/types';

  const COLUMNS = [
    'route',
    'city',
    'depart',
    'unused return',
    'round trip',
    'one way',
    'airline',
    'outbound flight',
    'seen',
    '',
  ];
  const NUMERIC_COLUMNS = ['round trip', 'one way', 'seen'];

  function tripKey(fare: Throwaway): string {
    return [fare.origin, fare.destination, fare.depart_date, fare.return_date].join('|');
  }

  const throwaways = createQuery<Throwaway[]>([], () => get('throwaways'));
</script>

<Panel
  title="throwaway round trips"
  note="a round trip that costs less than the one-way on the same day, with the return unused"
  error={throwaways.error}
>
  <table>
    <thead><HeaderRow labels={COLUMNS} numeric={NUMERIC_COLUMNS} /></thead>
    <tbody>
      {#each throwaways.value as fare (tripKey(fare))}
        <tr>
          <td>{routeLabel(fare.origin, fare.destination)}</td>
          <td>{fare.city} <span class="dim">{fare.country}</span></td>
          <td>{shortDate(fare.depart_date)}</td>
          <td class="dim">{shortDate(fare.return_date)}</td>
          <td class="num accent">{usd(fare.price)}</td>
          <td class="num dim">{usd(fare.one_way_price)}</td>
          <td>{fare.airline}</td>
          <td class="dim">{flightSummary(fare)}</td>
          <td class="num dim">{age(fare.seen_at)}</td>
          <td><ExternalLink href={fare.link}>book</ExternalLink></td>
        </tr>
      {:else}
        <tr>
          <td colspan="10" class="dim">
            None found yet. Cheap round trips get a matching one-way search automatically.
          </td>
        </tr>
      {/each}
    </tbody>
  </table>
</Panel>
