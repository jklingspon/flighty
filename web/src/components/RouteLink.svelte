<script lang="ts">
  import { routeLabel } from '../lib/format';
  import { hrefTo } from '../lib/router.svelte';

  let { origin, destination }: { origin: string; destination: string } = $props();
</script>

<a href={hrefTo('route', origin, destination)}>{routeLabel(origin, destination)}</a>

<style>
  a,
  a:hover {
    color: inherit;
    text-decoration: none;
  }
</style>
