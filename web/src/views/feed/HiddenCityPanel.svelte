<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import Panel from '../../components/Panel.svelte';
  import { get } from '../../lib/api';
  import { age, dateRange, dayAndDate, departureSummary, routeLabel, usd } from '../../lib/format';
  import { skiplaggedLink } from '../../lib/links';
  import { createQuery } from '../../lib/refresh.svelte';
  import type { HiddenCityBoard } from '../../lib/types';
  import FeedEntry from './FeedEntry.svelte';

  type Trip = HiddenCityBoard['trips'][number];

  const EMPTY_BOARD: HiddenCityBoard = { trips: [], one_ways: [] };

  const board = createQuery(EMPTY_BOARD, () => get<HiddenCityBoard>('hidden-city'), 'dealPulse');
  const isEmpty = $derived(!board.value.trips.length && !board.value.one_ways.length);

  function returnFlight(trip: Trip): string {
    const departure = departureSummary({
      t_depart: trip.back_t_depart,
      zone: trip.back_zone,
      flight_numbers: trip.back_flight_numbers,
    });
    return departure ? `${trip.back_airline}, ${departure}` : trip.back_airline;
  }
</script>

<Panel
  title="hidden-city"
  note="leave at the layover, carry-on only, one-way tickets"
  error={board.error}
>
  {#each board.value.trips as trip (`${trip.id}-${trip.nights}`)}
    <FeedEntry price={trip.total} tone="ok">
      <ExternalLink href={skiplaggedLink(trip)}>
        {routeLabel(trip.origin, trip.hidden_destination)}
        {trip.city}
      </ExternalLink>
      and back, {dateRange(trip)}
      <span class="dim">
        {usd(trip.saving)} under the {usd(trip.round_trip_price)} round trip. Out {usd(trip.price)}
        on {trip.airline}, ticketed to {trip.ticketed_destination}. Back {usd(trip.back_price)}
        {routeLabel(trip.back_origin, trip.back_destination)} on {returnFlight(trip)}. Seen
        {age(trip.last_seen)} ago.
      </span>
    </FeedEntry>
  {/each}
  {#each board.value.one_ways as fare (fare.id)}
    <FeedEntry price={fare.price}>
      <ExternalLink href={skiplaggedLink(fare)}>
        {routeLabel(fare.origin, fare.hidden_destination)}
        {fare.city}
      </ExternalLink>
      one way, {dayAndDate(fare.depart_date)}
      <span class="dim">
        {usd(fare.direct_price)} when ticketed there, {fare.airline}, ticketed to
        {fare.ticketed_destination}, seen {age(fare.last_seen)} ago
      </span>
    </FeedEntry>
  {/each}
  {#if isEmpty}
    <div class="dim">No hidden-city fare saves $50 and 30% right now.</div>
  {/if}
</Panel>
