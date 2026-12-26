<script lang="ts" generics="Rule extends WatchRule | WatchRuleDraft">
  import type { WatchRule, WatchRuleDraft } from '../../lib/types';

  let { rule = $bindable(), onchange }: { rule: Rule; onchange?: () => void } = $props();
</script>

<div class="limits">
  <label>back by <input type="date" bind:value={rule.return_by} {onchange} /></label>
  <label>
    leaving on
    <input bind:value={rule.weekdays} size="12" placeholder="Fri, Sat" {onchange} />
  </label>
  <label>not before <input type="time" bind:value={rule.leave_after} {onchange} /></label>
  <label>not after <input type="time" bind:value={rule.leave_before} {onchange} /></label>
  <label>
    longest flight
    <input type="number" min="0" bind:value={rule.max_hours} class="hours" {onchange} />
    hours, 0 is any
  </label>
  <label>
    without airlines
    <input bind:value={rule.avoid_airlines} size="10" placeholder="F9, NK" {onchange} />
  </label>
  <label>
    <input type="checkbox" bind:checked={rule.with_bag} {onchange} />
    price includes a carry-on
  </label>
</div>

<style>
  .limits {
    display: flex;
    flex-wrap: wrap;
    gap: 0.3rem 3ch;
    padding: 0.1rem 0 0.4rem 2ch;
    color: var(--dim);
  }
  .hours {
    width: 4.2rem;
  }
</style>
