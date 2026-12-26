<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import Panel from '../../components/Panel.svelte';
  import { get } from '../../lib/api';
  import {
    age,
    cabinLabel,
    dateRange,
    departureSummary,
    flightSummary,
    routeLabel,
    tripLabel,
    usd,
  } from '../../lib/format';
  import { createQuery } from '../../lib/refresh.svelte';
  import type { Hunt, SplitPart, SplitPlan, WatchedTrip } from '../../lib/types';
  import FeedEntry from './FeedEntry.svelte';

  const hunts = createQuery<Hunt[]>([], () => get('hunts'), 'dealPulse');
  const matches = createQuery<WatchedTrip[]>([], () => get('rules/matches'), 'dealPulse');

  function planName(plan: SplitPlan): string {
    return plan.plan === 'one-ways' ? 'two one-way tickets' : `separate tickets via ${plan.plan}`;
  }

  function partLabel(part: SplitPart): string {
    const dates = dateRange({ depart_date: part.part_depart, return_date: part.part_return });
    const priced = `${routeLabel(part.origin, part.destination)} ${usd(part.price)} ${dates}`;
    const departure = departureSummary(part);
    return departure ? `${priced} (${departure})` : priced;
  }

  function partsInOrder(plan: SplitPlan): string {
    return plan.parts.map(partLabel).join(', then ');
  }

  function matchDetails(trip: WatchedTrip): string {
    const details = [
      tripLabel(trip.nights),
      cabinLabel(trip.cabin),
      trip.airline,
      flightSummary(trip),
      trip.rule,
      `found ${age(trip.found_at)} ago`,
    ];
    return details.join(', ');
  }
</script>

<Panel
  title="watched trips"
  note="each watch rule's cheapest dates so far, then confirmed fares under its ceiling"
  error={hunts.error || matches.error}
>
  {#each hunts.value as hunt (hunt.id)}
    <FeedEntry>
      <b>{hunt.name}</b>
      <span class="dim">
        {hunt.searched} date pairs searched, ceiling {usd(hunt.max_price)}
      </span>
      {#each hunt.cheapest as cell (cell.depart_date + cell.return_date)}
        <div>
          <span class={{ ok: cell.price <= hunt.max_price }}>{usd(cell.price)}</span>
          <ExternalLink href={cell.link}>{routeLabel(cell.origin, cell.destination)}</ExternalLink>
          {dateRange(cell)}
          <span class="dim">{departureSummary(cell)}</span>
        </div>
      {/each}
      {#each hunt.splits as plan, position (position)}
        <div>
          <span class="ok">{usd(plan.total)}</span> as {planName(plan)},
          {usd(plan.saving)} under the through fare of {usd(plan.through_price)}
          <span class="dim">{partsInOrder(plan)}. No protection if a leg is missed.</span>
        </div>
      {/each}
    </FeedEntry>
  {/each}
  {#each matches.value as trip (trip.id)}
    <FeedEntry price={trip.price} title={flightSummary(trip)}>
      <ExternalLink href={trip.link}>
        {routeLabel(trip.origin, trip.destination)}
        {trip.city ?? ''}
      </ExternalLink>
      {dateRange(trip)}
      <span class="dim">{matchDetails(trip)}</span>
    </FeedEntry>
  {:else}
    <div class="dim">No matches yet. Add watch rules in the setup view (key 6).</div>
  {/each}
</Panel>
