<script lang="ts">
  import { usd } from '../lib/format';

  let { price, bagFee = 0 }: { price: number; bagFee?: number } = $props();
</script>

<td class="num">
  <span class="price">{usd(price)}</span>
  {#if bagFee}<div class="second notice">+{usd(bagFee)} bag</div>{/if}
</td>

<style>
  .price {
    font-weight: 700;
  }
  .second {
    color: var(--notice);
  }
</style>
