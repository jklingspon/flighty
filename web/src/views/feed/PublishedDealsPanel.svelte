<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import Panel from '../../components/Panel.svelte';
  import { get } from '../../lib/api';
  import { age } from '../../lib/format';
  import { createQuery } from '../../lib/refresh.svelte';
  import type { Tip } from '../../lib/types';
  import FeedEntry from './FeedEntry.svelte';

  const tips = createQuery<Tip[]>([], () => get('tips'), 'dealPulse');

  function namesYourPlaces(tip: Tip): boolean {
    return Boolean(tip.matched || tip.destinations);
  }
</script>

<Panel
  title="published deals"
  note="highlighted when they name one of your origins or destinations"
  error={tips.error}
>
  {#each tips.value as tip (tip.id)}
    <FeedEntry>
      <span class="dim">{age(tip.published_at)}</span>
      {#if tip.mistake}<span class="tag bad">mistake</span>{/if}
      <ExternalLink href={tip.link} muted={!namesYourPlaces(tip)}>{tip.title}</ExternalLink>
      <span class="dim">{tip.source}</span>
    </FeedEntry>
  {:else}
    <div class="dim">No feed items yet. Feeds are read every 30 minutes.</div>
  {/each}
</Panel>
