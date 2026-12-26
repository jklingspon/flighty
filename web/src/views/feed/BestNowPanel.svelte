<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { get } from '../../lib/api';
  import {
    age,
    clockLabel,
    nightsLabel,
    percent,
    routeLabel,
    shortDate,
    usd,
    weekday,
  } from '../../lib/format';
  import { createQuery } from '../../lib/refresh.svelte';
  import { discount } from '../../lib/scoring';
  import type { CompleteTrip, GroupBest, TripLeg } from '../../lib/types';

  const COLUMNS = [
    'group',
    'bought as',
    'out, then back',
    'airline',
    'checked',
    'off',
    'total',
    'book',
  ];
  const NUMERIC_COLUMNS = ['checked', 'off', 'total'];

  const bestNow = createQuery<GroupBest[]>([], () => get('best-now'), 'dealPulse');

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
  <div>
    {routeLabel(flight.origin, flight.destination)}
    <span class="dim">{weekday(flight.date)}</span>
    {shortDate(flight.date)}
    {clockLabel(flight.t_depart)}
    <span class="dim numbers">{flight.flight_numbers}</span>
  </div>
{/snippet}

{#snippet tickets(trip: CompleteTrip)}
  {#if trip.out.price === undefined}
    <ExternalLink href={trip.link}>both flights</ExternalLink>
  {:else}
    <div><ExternalLink href={trip.out.link}>out {usd(trip.out.price)}</ExternalLink></div>
    {#if trip.back?.price !== undefined}
      <ExternalLink href={trip.back.link}>back {usd(trip.back.price)}</ExternalLink>
    {/if}
  {/if}
{/snippet}

<Panel
  title="best now by group"
  note="complete trips out and back, with a booking link for every ticket"
  error={bestNow.error}
>
  <table>
    <thead><HeaderRow labels={COLUMNS} numeric={NUMERIC_COLUMNS} /></thead>
    {#each bestNow.value as best (best.group)}
      <tbody class="group">
        {#each best.trips as trip, position (trip.kind)}
          <tr>
            <td class="name">{position === 0 ? best.group : ''}</td>
            <td>
              {trip.back ? trip.kind : 'one way so far'}
              {#if trip.nights}<div class="second">{nightsLabel(trip.nights)}</div>{/if}
            </td>
            <td>
              {@render leg(trip.out)}
              {#if trip.back}
                {@render leg(trip.back)}
              {:else}
                <span class="dim">searching for the way back</span>
              {/if}
            </td>
            <td>
              <div class="airlines" title={trip.airlines}>{trip.airlines}</div>
              {#if trip.bag_fees}<span class="notice">+{usd(trip.bag_fees)} bags</span>{/if}
            </td>
            <td class="num dim">{age(trip.seen_at)}</td>
            <td class="num accent">{percentUnderTypical(trip)}</td>
            <td class="num"><b>{usd(trip.total)}</b></td>
            <td>{@render tickets(trip)}</td>
          </tr>
        {/each}
      </tbody>
    {:else}
      <tbody><tr><td colspan="8" class="dim">No scored live fares yet.</td></tr></tbody>
    {/each}
  </table>
</Panel>

<style>
  .group tr:not(:last-child) td {
    border-bottom: none;
  }
  .airlines {
    max-width: 26ch;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  @media (max-width: 1000px) {
    .name {
      max-width: 13ch;
      white-space: normal;
    }
    .airlines {
      max-width: 14ch;
    }
    .numbers {
      display: none;
    }
  }
</style>
