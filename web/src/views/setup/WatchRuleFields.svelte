<script lang="ts" generics="Rule extends WatchRule | WatchRuleDraft">
  import { tripKindName } from '../../lib/format';
  import type { WatchRule, WatchRuleDraft } from '../../lib/types';

  let {
    rule = $bindable(),
    onchange,
    onlimits,
  }: { rule: Rule; onchange?: () => void; onlimits: () => void } = $props();

  const limitCount = $derived(
    [
      rule.return_by,
      rule.weekdays,
      rule.leave_after,
      rule.leave_before,
      rule.max_hours,
      rule.avoid_airlines,
      rule.with_bag,
    ].filter(Boolean).length,
  );
</script>

<td>
  <input bind:value={rule.name} size="16" placeholder="name" aria-label="rule name" {onchange} />
</td>
<td><input bind:value={rule.origins} size="10" aria-label="origins" {onchange} /></td>
<td>
  <input
    bind:value={rule.destinations}
    size="14"
    placeholder="Tokyo, Osaka"
    aria-label="destinations"
    {onchange}
  />
</td>
<td>
  <select bind:value={rule.trip} aria-label="trip kind" {onchange}>
    <option value="rt">{tripKindName('rt')}</option>
    <option value="ow">{tripKindName('ow')}</option>
    <option value="any">either</option>
  </select>
</td>
<td>
  <input
    type="date"
    bind:value={rule.depart_from}
    class="date"
    aria-label="earliest departure"
    {onchange}
  />
  <span class="dim">to</span>
  <input
    type="date"
    bind:value={rule.depart_to}
    class="date"
    aria-label="latest departure"
    {onchange}
  />
</td>
<td>
  <input
    type="number"
    min="0"
    bind:value={rule.min_nights}
    class="tiny"
    aria-label="fewest nights"
    {onchange}
  />
  <span class="dim">to</span>
  <input
    type="number"
    min="0"
    bind:value={rule.max_nights}
    class="tiny"
    aria-label="most nights"
    {onchange}
  />
</td>
<td>
  <span class="dim">$</span>
  <input
    type="number"
    min="1"
    bind:value={rule.max_price}
    class="narrow"
    aria-label="highest price"
    {onchange}
  />
</td>
<td>
  <input
    type="number"
    min="0"
    max="2"
    bind:value={rule.max_stops}
    class="tiny"
    aria-label="most stops"
    {onchange}
  />
</td>
<td>
  <button class="link" onclick={onlimits}>{limitCount ? `${limitCount} set` : 'none'}</button>
</td>
<td>
  <input type="checkbox" bind:checked={rule.enabled} aria-label="enabled" {onchange} />
</td>

<style>
  .narrow {
    width: 5rem;
  }
  .tiny {
    width: 4.2rem;
  }
  .date {
    width: 9.5rem;
  }
</style>
