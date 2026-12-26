<script lang="ts">
  import CheckFareButton from '../../components/CheckFareButton.svelte';
  import ExternalLink from '../../components/ExternalLink.svelte';
  import FlightCell from '../../components/FlightCell.svelte';
  import PlaceCell from '../../components/PlaceCell.svelte';
  import PriceCell from '../../components/PriceCell.svelte';
  import WhenCell from '../../components/WhenCell.svelte';
  import type { Attempt } from '../../lib/attempt.svelte';
  import { age, percentBelow, sourceLabel, usd, zScore } from '../../lib/format';
  import { openRouteFromRow } from '../../lib/rowClick';
  import { zTone } from '../../lib/scoring';
  import type { RadarFare } from '../../lib/types';

  let { fare, checking }: { fare: RadarFare; checking: Attempt } = $props();
</script>

<tr class="clickable" onclick={(click) => openRouteFromRow(click, fare)}>
  <PlaceCell place={fare} />
  <PriceCell price={fare.price} bagFee={fare.bag_fee} />
  <td class="num dim">{usd(fare.expected)}</td>
  <td class="num">
    {percentBelow(fare)}
    <div class={['second', zTone(fare.z)]}>{zScore(fare.z)}</div>
  </td>
  <WhenCell trip={fare} />
  <FlightCell flight={fare} />
  <td class="num">
    {age(fare.last_seen)}
    <div class="second">{sourceLabel(fare.source)}</div>
  </td>
  <td>
    <ExternalLink href={fare.link}>book</ExternalLink>
    <div class="second"><CheckFareButton {fare} {checking} /></div>
  </td>
</tr>
