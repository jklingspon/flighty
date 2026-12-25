<script lang="ts">
  import FailureNote from '../../components/FailureNote.svelte';
  import { go } from '../../lib/router.svelte';
  import type { RouteData } from '../../lib/types';

  let {
    origin,
    destination,
    data,
    message,
    failure,
    onsweep,
  }: {
    origin: string;
    destination: string;
    data: RouteData | null;
    message: string;
    failure: string;
    onsweep: () => void;
  } = $props();

  let originInput = $derived(origin);
  let destinationInput = $derived(destination);

  const distanceKm = $derived(Math.round(data?.distance_km ?? 0).toLocaleString());

  function airportCode(input: string): string {
    return input.trim().toUpperCase();
  }

  function open(event: SubmitEvent): void {
    event.preventDefault();
    go('route', airportCode(originInput), airportCode(destinationInput));
  }
</script>

<form class="row" onsubmit={open}>
  <input
    bind:value={originInput}
    size="5"
    placeholder="FROM"
    maxlength="3"
    aria-label="origin airport"
  />
  <span class="dim">&gt;</span>
  <input
    bind:value={destinationInput}
    size="5"
    placeholder="TO"
    maxlength="3"
    aria-label="destination airport"
  />
  <button>open</button>
  {#if data}
    <strong>{data.origin.city} to {data.destination.city}, {data.destination.country}</strong>
    <span class="dim">{distanceKm} km</span>
    <button type="button" class="warn" onclick={onsweep}>sweep dates</button>
    {#if data.sweep.queued}
      <span class="dim">{data.sweep.queued} searches pending</span>
    {/if}
    <span class="dim" role="status">{message}</span>
    <FailureNote message={failure} />
  {/if}
</form>

<style>
  input {
    text-transform: uppercase;
  }
</style>
