<script lang="ts">
  import RouteLink from './RouteLink.svelte';

  type Place = {
    origin: string;
    destination: string;
    city?: string | null;
    country?: string | null;
  };

  let { place }: { place: Place } = $props();
</script>

<td>
  <RouteLink origin={place.origin} destination={place.destination} />
  <div class="second city" title="{place.city}, {place.country}">
    <span class="name">{place.city}</span>
    {place.country}
  </div>
</td>

<style>
  .city {
    max-width: 30ch;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .name {
    color: var(--ink);
  }
</style>
