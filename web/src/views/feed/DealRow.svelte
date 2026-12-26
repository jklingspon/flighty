<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import FlightCell from '../../components/FlightCell.svelte';
  import PlaceCell from '../../components/PlaceCell.svelte';
  import PriceCell from '../../components/PriceCell.svelte';
  import WhenCell from '../../components/WhenCell.svelte';
  import { age, percentBelow, timeSpan, usd, zScore } from '../../lib/format';
  import { openRouteFromRow } from '../../lib/rowClick';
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
</script>

<tr
  class={['clickable', { expired: deal.state === 'expired' }]}
  onclick={(click) => openRouteFromRow(click, deal)}
>
  <PlaceCell place={deal} />
  <PriceCell price={deal.price} bagFee={deal.bag_fee} />
  <td class="num">
    {usd(deal.expected)}
    {#if deal.cheaper_nearby}
      <div class="second">
        <ExternalLink class="notice" href={deal.cheaper_nearby.link}>
          {deal.cheaper_nearby.origin}
          {usd(deal.cheaper_nearby.price)}
        </ExternalLink>
      </div>
    {/if}
  </td>
  <td class="num">
    {percentBelow(deal)}
    <div class={['second', zTone(deal.z)]}>{zScore(deal.z)}</div>
  </td>
  <WhenCell trip={deal} />
  <FlightCell flight={deal} />
  <td>
    {#if deal.tier === 'mistake'}<span class="tag bad">mistake</span>{/if}
    <span class={STATE_TONES[deal.state]}>{stateLabel()}</span>
    <div class="second">checked {age(t_checked)} ago</div>
  </td>
  <td><ExternalLink href={deal.link}>book</ExternalLink></td>
</tr>

<style>
  .expired {
    opacity: 0.62;
  }
</style>
