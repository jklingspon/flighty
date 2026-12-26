<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { get } from '../../lib/api';
  import { age, clockLabel, percent, routeLabel, shortDate, usd, weekday } from '../../lib/format';
  import { createQuery } from '../../lib/refresh.svelte';
  import { discount } from '../../lib/scoring';
  import type { CompleteTrip, GroupBest, TripLeg } from '../../lib/types';

  const COLUMNS = [
    'group',
    'bought as',
    'fly out',
    'fly back',
    'length',
    'airline',
    'checked',
    'off',
    'total',
    'book',
  ];
  const NUMERIC_COLUMNS = ['length', 'checked', 'off', 'total'];

  const bestNow = createQuery<GroupBest[]>([], () => get('best-now'), 'dealPulse');

  function nightsLabel(nights: number | null): string {
    return nights === null ? '' : `${nights}n`;
  }

  function percentUnderTypical(trip: CompleteTrip): string {
    const share = discount({
      price: trip.total,
      expected: trip.typical,
      bag_fee: trip.bag_fees,
    });
    return share !== null && share < 0 ? percent(share) : '';
  }
</script>

{#snippet leg(flight: TripLeg)}
  {routeLabel(flight.origin, flight.destination)}
  <span class="dim">{weekday(flight.date)}</span>
  {shortDate(flight.date)}
  {clockLabel(flight.t_depart)}
  <span class="dim">{flight.flight_numbers}</span>
{/snippet}

{#snippet tickets(trip: CompleteTrip)}
  {#if trip.out.price === undefined}
    <ExternalLink href={trip.link}>both flights</ExternalLink>
  {:else}
    <ExternalLink href={trip.out.link}>out {usd(trip.out.price)}</ExternalLink>
    {#if trip.back?.price !== undefined}
      <ExternalLink href={trip.back.link}>back {usd(trip.back.price)}</ExternalLink>
    {/if}
  {/if}
{/snippet}

<Panel
  title="best now by group"
  note="complete trips, out and back, with one total and a booking link for every ticket"
  error={bestNow.error}
>
  <div class="scroll">
    <table>
      <thead><HeaderRow labels={COLUMNS} numeric={NUMERIC_COLUMNS} /></thead>
      {#each bestNow.value as best (best.group)}
        <tbody class="group">
          {#each best.trips as trip, position (trip.kind)}
            <tr>
              <td>{position === 0 ? best.group : ''}</td>
              <td class="dim">{trip.back ? trip.kind : 'one way so far'}</td>
              <td>{@render leg(trip.out)}</td>
              <td>
                {#if trip.back}
                  {@render leg(trip.back)}
                {:else}
                  <span class="dim">searching</span>
                {/if}
              </td>
              <td class="num">{nightsLabel(trip.nights)}</td>
              <td class="airlines" title={trip.airlines}>
                {trip.airlines}
                {#if trip.bag_fees}
                  <span class="notice">+{usd(trip.bag_fees)} bags</span>
                {/if}
              </td>
              <td class="num dim">{age(trip.seen_at)}</td>
              <td class="num accent">{percentUnderTypical(trip)}</td>
              <td class="num"><b>{usd(trip.total)}</b></td>
              <td class="book">{@render tickets(trip)}</td>
            </tr>
          {/each}
        </tbody>
      {:else}
        <tbody><tr><td colspan="10" class="dim">No scored live fares yet.</td></tr></tbody>
      {/each}
    </table>
  </div>
</Panel>

<style>
  .group tr:first-child td {
    border-top: 1px solid var(--rule);
  }
  .group td {
    border-bottom: none;
  }
  .airlines {
    max-width: 26ch;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .book :global(a + a) {
    margin-left: 1ch;
  }
</style>
