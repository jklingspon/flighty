<script lang="ts">
  import AirlineWithBagFee from '../../components/AirlineWithBagFee.svelte';
  import CheckFareButton from '../../components/CheckFareButton.svelte';
  import ExternalLink from '../../components/ExternalLink.svelte';
  import Panel from '../../components/Panel.svelte';
  import SortHeaderRow from '../../components/SortHeaderRow.svelte';
  import { createAttempt } from '../../lib/attempt.svelte';
  import {
    age,
    cabinLabel,
    dayAndDate,
    flightSummary,
    sourceLabel,
    usd,
    zScore,
  } from '../../lib/format';
  import { zTone } from '../../lib/scoring';
  import { createSort, type Column } from '../../lib/sort.svelte';
  import type { Fare } from '../../lib/types';

  const CHEAPEST_SHOWN = 14;

  const PRICE_COLUMN: Column<Fare> = { label: 'price', value: (fare) => fare.price, numeric: true };
  const COLUMNS: Column<Fare>[] = [
    { label: 'trip', value: (fare) => fare.nights ?? 0 },
    { label: 'depart', value: (fare) => fare.depart_date },
    { label: 'return', value: (fare) => fare.return_date },
    PRICE_COLUMN,
    { label: 'z', value: (fare) => fare.z, numeric: true },
    { label: 'airline', value: (fare) => fare.airline },
    { label: 'cabin', value: (fare) => fare.cabin },
    { label: 'outbound flight', value: (fare) => fare.duration_min },
    { label: 'seen', value: (fare) => -fare.last_seen, numeric: true },
  ];

  let {
    roundTrips,
    oneWays,
    onqueued,
  }: { roundTrips: Fare[]; oneWays: Fare[]; onqueued: () => void } = $props();

  const checking = createAttempt();
  const sort = createSort(PRICE_COLUMN);
  const fares = $derived(sort.apply([...cheapest(roundTrips), ...cheapest(oneWays)]));

  function cheapest(candidates: Fare[]): Fare[] {
    const byPrice = [...candidates].sort((first, second) => first.price - second.price);
    return byPrice.slice(0, CHEAPEST_SHOWN);
  }

  function lengthLabel(fare: Fare): string {
    return fare.nights ? `${fare.nights} nights` : 'one way';
  }

  function provenance(fare: Fare): string {
    return fare.state === 'stale' ? 'stale' : sourceLabel(fare.source);
  }
</script>

<Panel
  title="cheapest current fares"
  note="source and age of each price, with a live re-check on request"
  error={checking.failure}
>
  <table>
    <thead>
      <SortHeaderRow {sort} columns={COLUMNS} actionColumns={2} />
    </thead>
    <tbody>
      {#each fares as fare (fare.depart_date + fare.return_date)}
        <tr class={{ dim: fare.state === 'stale' }}>
          <td class="dim">{lengthLabel(fare)}</td>
          <td>{dayAndDate(fare.depart_date)}</td>
          <td>{fare.return_date ? dayAndDate(fare.return_date) : ''}</td>
          <td class="num">{usd(fare.price)}</td>
          <td class={['num', zTone(fare.z)]}>{zScore(fare.z)}</td>
          <td><AirlineWithBagFee airline={fare.airline} bagFee={fare.bag_fee} /></td>
          <td class="dim">{cabinLabel(fare.cabin)}</td>
          <td class="dim flight">{flightSummary(fare)}</td>
          <td class="num dim">{age(fare.last_seen)} {provenance(fare)}</td>
          <td><ExternalLink href={fare.link}>book</ExternalLink></td>
          <td><CheckFareButton {fare} {checking} {onqueued} /></td>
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
