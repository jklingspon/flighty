<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import RouteLink from '../../components/RouteLink.svelte';
  import SortHeaderRow from '../../components/SortHeaderRow.svelte';
  import { epochDaysOf, isoDateOnDay } from '../../lib/dates';
  import { fareId, NO_FILTER, toQuery } from '../../lib/fareFilter';
  import {
    age,
    dayAndDate,
    flightSummary,
    nightsLabel,
    routeLabel,
    sourceLabel,
    usd,
  } from '../../lib/format';
  import { hrefTo } from '../../lib/router.svelte';
  import { createSort, type Column, type HeaderCell } from '../../lib/sort.svelte';
  import type { OneWayPair, RadarFare } from '../../lib/types';

  const TOTAL: Column<OneWayPair> = {
    label: 'total',
    value: (pair) => pair.price_with_bags,
    numeric: true,
  };
  const COLUMNS: HeaderCell<OneWayPair>[] = [
    { label: 'out, then back', value: (pair) => pair.way_out.origin + pair.way_out.destination },
    { label: 'dates', value: (pair) => pair.way_out.depart_date },
    [
      { label: 'nights', value: (pair) => pair.nights },
      { label: 'in between', value: (pair) => pair.gap_km },
    ],
    { label: 'airline', value: (pair) => pair.way_out.airline },
    { label: 'seen', value: (pair) => -oldestCheck(pair), numeric: true },
    TOTAL,
  ];

  let { pairs }: { pairs: OneWayPair[] } = $props();

  const sort = createSort(TOTAL);
  const sorted = $derived(sort.apply(pairs));

  function legsOf({ way_out, way_back }: OneWayPair): RadarFare[] {
    return [way_out, way_back];
  }

  function searchBetween({ way_out, way_back }: OneWayPair): string {
    const filter = {
      ...NO_FILTER,
      origins: way_out.destination,
      destinations: way_back.origin,
      trip: 'ow' as const,
      depart_from: isoDateOnDay(epochDaysOf(way_out.depart_date) + 1),
      depart_to: way_back.depart_date,
    };
    return hrefTo('search', toQuery(filter));
  }

  function oldestCheck({ way_out, way_back }: OneWayPair): number {
    return Math.min(way_out.last_seen, way_back.last_seen);
  }

  function pairId({ way_out, way_back }: OneWayPair): string {
    return `${fareId(way_out)} ${fareId(way_back)}`;
  }
</script>

{#snippet flight(leg: RadarFare)}
  <div class="flight" title={flightSummary(leg)}>
    {leg.airline} <span class="dim">{flightSummary(leg)}</span>
  </div>
{/snippet}

<table>
  <thead>
    <SortHeaderRow {sort} columns={COLUMNS} actionColumns={1} />
  </thead>
  <tbody>
    {#each sorted as pair (pairId(pair))}
      <tr>
        <td>
          {#each legsOf(pair) as leg (fareId(leg))}
            <div><RouteLink origin={leg.origin} destination={leg.destination} /></div>
          {/each}
        </td>
        <td>
          {#each legsOf(pair) as leg (fareId(leg))}<div>{dayAndDate(leg.depart_date)}</div>{/each}
        </td>
        <td>
          {nightsLabel(pair.nights)}
          {#if pair.gap_km}
            <div>
              <a href={searchBetween(pair)} title="search one-ways between the two cities">
                {routeLabel(pair.way_out.destination, pair.way_back.origin)}
              </a>
              <span class="dim">{pair.gap_km.toLocaleString('en-US')} km</span>
            </div>
          {/if}
        </td>
        <td class="flights">
          {#each legsOf(pair) as leg (fareId(leg))}{@render flight(leg)}{/each}
        </td>
        <td class="num dim">
          {#each legsOf(pair) as leg (fareId(leg))}
            <div>{sourceLabel(leg.source)} {age(leg.last_seen)}</div>
          {/each}
        </td>
        <td class="num">
          <b>{usd(pair.price)}</b>
          {#if pair.price_with_bags > pair.price}
            <div class="notice">+{usd(pair.price_with_bags - pair.price)} bags</div>
          {/if}
        </td>
        <td>
          <div>
            <ExternalLink href={pair.way_out.link}>out {usd(pair.way_out.price)}</ExternalLink>
          </div>
          <ExternalLink href={pair.way_back.link}>back {usd(pair.way_back.price)}</ExternalLink>
        </td>
      </tr>
    {/each}
  </tbody>
</table>

<style>
  .flights {
    width: 100%;
    max-width: 0;
    min-width: 30ch;
  }
  .flight {
    overflow: hidden;
    text-overflow: ellipsis;
  }
</style>
