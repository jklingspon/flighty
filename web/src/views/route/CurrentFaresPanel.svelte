<script lang="ts">
  import CheckFareButton from '../../components/CheckFareButton.svelte';
  import ExternalLink from '../../components/ExternalLink.svelte';
  import FlightCell from '../../components/FlightCell.svelte';
  import Panel from '../../components/Panel.svelte';
  import PriceCell from '../../components/PriceCell.svelte';
  import SortHeaderRow from '../../components/SortHeaderRow.svelte';
  import WhenCell from '../../components/WhenCell.svelte';
  import { createAttempt } from '../../lib/attempt.svelte';
  import { age, sourceLabel, zScore } from '../../lib/format';
  import { zTone } from '../../lib/scoring';
  import { createSort, type Column, type HeaderCell } from '../../lib/sort.svelte';
  import type { Fare } from '../../lib/types';

  const CHEAPEST_SHOWN = 14;

  const PRICE_COLUMN: Column<Fare> = { label: 'price', value: (fare) => fare.price, numeric: true };
  const COLUMNS: HeaderCell<Fare>[] = [
    [
      { label: 'dates', value: (fare) => fare.depart_date },
      { label: 'nights', value: (fare) => fare.nights ?? 0 },
    ],
    PRICE_COLUMN,
    { label: 'z', value: (fare) => fare.z, numeric: true },
    [
      { label: 'airline', value: (fare) => fare.airline },
      { label: 'flight time', value: (fare) => fare.duration_min },
    ],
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
      <SortHeaderRow {sort} columns={COLUMNS} actionColumns={1} />
    </thead>
    <tbody>
      {#each fares as fare (fare.depart_date + fare.return_date)}
        <tr class={{ dim: fare.state === 'stale' }}>
          <WhenCell trip={fare} />
          <PriceCell price={fare.price} bagFee={fare.bag_fee} />
          <td class={['num', zTone(fare.z)]}>{zScore(fare.z)}</td>
          <FlightCell flight={fare} />
          <td class="num">
            {age(fare.last_seen)}
            <div class="second">{provenance(fare)}</div>
          </td>
          <td>
            <ExternalLink href={fare.link}>book</ExternalLink>
            <div class="second"><CheckFareButton {fare} {checking} {onqueued} /></div>
          </td>
        </tr>
      {/each}
    </tbody>
  </table>
</Panel>
