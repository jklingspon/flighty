<script lang="ts">
  import AirlineWithBagFee from '../../components/AirlineWithBagFee.svelte';
  import ExternalLink from '../../components/ExternalLink.svelte';
  import RouteLink from '../../components/RouteLink.svelte';
  import { isOnControl } from '../../lib/dom';
  import {
    age,
    cabinLabel,
    dateRange,
    flightSummary,
    percentBelow,
    timeSpan,
    tripLabel,
    usd,
    zScore,
  } from '../../lib/format';
  import { go } from '../../lib/router.svelte';
  import { zTone } from '../../lib/scoring';
  import type { Deal } from '../../lib/types';

  const STATE_TONES: Record<Deal['state'], string> = {
    candidate: 'notice',
    live: 'ok',
    expired: 'dim',
  };

  let { deal }: { deal: Deal } = $props();

  const t_checked = $derived(deal.expired_at ?? deal.verified_at ?? deal.created_at);

  function expiryLabel(): string {
    const lasted = timeSpan((deal.expired_at ?? deal.created_at) - deal.created_at);
    const reason = deal.expired_price ? `rose to ${usd(deal.expired_price)}` : deal.expiry_reason;
    return `${reason || 'gone'}, lasted ${lasted}`;
  }

  function stateLabel(): string {
    if (deal.state === 'candidate') return 'unverified';
    return deal.state === 'live' ? 'live' : expiryLabel();
  }

  function openRoute(event: MouseEvent): void {
    if (isOnControl(event)) return;
    go('route', deal.origin, deal.destination);
  }
</script>

<tr class={['clickable', { expired: deal.state === 'expired' }]} onclick={openRoute}>
  <td><span class={['tag', deal.tier === 'mistake' ? 'bad' : 'accent']}>{deal.tier}</span></td>
  <td><RouteLink origin={deal.origin} destination={deal.destination} /></td>
  <td>{deal.city ?? ''} <span class="dim country">{deal.country ?? ''}</span></td>
  <td class="dim">{tripLabel(deal.nights)}</td>
  <td class="num price">{usd(deal.price)}</td>
  <td>
    {#if deal.cheaper_nearby}
      <ExternalLink class="notice" href={deal.cheaper_nearby.link}>
        {deal.cheaper_nearby.origin}
        {usd(deal.cheaper_nearby.price)}
      </ExternalLink>
    {/if}
  </td>
  <td class="num dim">{usd(deal.expected)}</td>
  <td class="num">{percentBelow(deal)}</td>
  <td class={['num', zTone(deal.z)]}>{zScore(deal.z)}</td>
  <td>{dateRange(deal)}</td>
  <td><AirlineWithBagFee airline={deal.airline} bagFee={deal.bag_fee} /></td>
  <td class="dim">{cabinLabel(deal.cabin)}</td>
  <td class="dim flight">{flightSummary(deal)}</td>
  <td class={STATE_TONES[deal.state]}>{stateLabel()}</td>
  <td class="num dim">{age(t_checked)}</td>
  <td><ExternalLink href={deal.link}>book</ExternalLink></td>
</tr>

<style>
  .flight {
    white-space: normal;
  }
  .price {
    font-weight: 700;
  }
  .expired td {
    color: var(--faint);
  }
  .expired .price {
    text-decoration: line-through;
  }
  @media (max-width: 1500px) {
    .country {
      display: none;
    }
  }
</style>
