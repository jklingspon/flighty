<script lang="ts">
  import AirlineWithBagFee from '../../components/AirlineWithBagFee.svelte';
  import CheckFareButton from '../../components/CheckFareButton.svelte';
  import ExternalLink from '../../components/ExternalLink.svelte';
  import RouteLink from '../../components/RouteLink.svelte';
  import { isOnControl } from '../../lib/dom';
  import {
    age,
    cabinLabel,
    dateRange,
    flightSummary,
    percentBelow,
    sourceLabel,
    tripLabel,
    usd,
    zScore,
  } from '../../lib/format';
  import { go } from '../../lib/router.svelte';
  import { zTone } from '../../lib/scoring';
  import type { RadarFare } from '../../lib/types';

  let { fare }: { fare: RadarFare } = $props();

  function openRoute(event: MouseEvent): void {
    if (isOnControl(event)) return;
    go('route', fare.origin, fare.destination);
  }
</script>

<tr class="clickable" onclick={openRoute}>
  <td><RouteLink origin={fare.origin} destination={fare.destination} /></td>
  <td class="city" title="{fare.city}, {fare.country}">
    {fare.city} <span class="dim">{fare.country}</span>
  </td>
  <td class="num">{usd(fare.price)}</td>
  <td class="num dim">{usd(fare.expected)}</td>
  <td class="num">{percentBelow(fare)}</td>
  <td class={['num', zTone(fare.z)]}>{zScore(fare.z)}</td>
  <td>{dateRange(fare)}</td>
  <td class="dim">{tripLabel(fare.nights)}</td>
  <td class="city"><AirlineWithBagFee airline={fare.airline} bagFee={fare.bag_fee} /></td>
  <td class="dim">{cabinLabel(fare.cabin)}</td>
  <td class="dim flight" title={flightSummary(fare)}>{flightSummary(fare)}</td>
  <td class="num dim">{age(fare.last_seen)} {sourceLabel(fare.source)}</td>
  <td><ExternalLink href={fare.link}>book</ExternalLink></td>
  <td><CheckFareButton {fare} /></td>
</tr>

<style>
  .flight {
    max-width: 24rem;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .city {
    max-width: 11rem;
    overflow: hidden;
    text-overflow: ellipsis;
  }
</style>
