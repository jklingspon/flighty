<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import Panel from '../../components/Panel.svelte';
  import { get } from '../../lib/api';
  import { age, cabinLabel, dateRange, routeLabel, timeSpan, usd } from '../../lib/format';
  import { createQuery } from '../../lib/refresh.svelte';
  import type { Collapse, CollapseSweep } from '../../lib/types';
  import FeedEntry from './FeedEntry.svelte';

  const NOT_SWEPT_YET: CollapseSweep = { hits: [], cycle_age_s: null };

  const sweep = createQuery(NOT_SWEPT_YET, () => get<CollapseSweep>('collapses'), 'dealPulse');
  const sweepNote = $derived(
    sweep.value.cycle_age_s === null
      ? 'first world sweep still running'
      : `your destinations last swept within ${timeSpan(sweep.value.cycle_age_s)}`,
  );

  function confirmation(hit: Collapse): string {
    const confirmed: string[] = [];
    if (hit.confirmed_one_way) confirmed.push(`live one way ${usd(hit.confirmed_one_way)}`);
    if (hit.confirmed_round_trip) {
      confirmed.push(`live round trip ${usd(hit.confirmed_round_trip)}`);
    }
    if (confirmed.length) return confirmed.join(', ');
    return hit.checked_at ? 'live search found no fare' : 'live search pending';
  }
</script>

<Panel title="price collapses" note={sweepNote} error={sweep.error}>
  {#each sweep.value.hits as hit (hit.id)}
    <FeedEntry price={hit.price} tone="bad">
      <ExternalLink href={hit.link}>
        {routeLabel(hit.origin, hit.destination)}
        {hit.city ?? ''}
      </ExternalLink>
      {cabinLabel(hit.cabin)}, {dateRange(hit)}
      <span class="dim">
        {hit.reason} ({usd(hit.usual)}), {confirmation(hit)}, {age(hit.at)} ago
      </span>
    </FeedEntry>
  {:else}
    <div class="dim">
      None in the last 7 days. The sweep prices every continent and each of your countries, and
      flags a price far below its usual level.
    </div>
  {/each}
</Panel>
