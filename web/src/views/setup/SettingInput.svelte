<script lang="ts">
  import type { SettingValue } from '../../lib/types';

  let {
    value = $bindable(),
    label,
    onchange,
  }: { value: SettingValue; label: string; onchange: () => void } = $props();
</script>

{#if typeof value === 'boolean'}
  <input type="checkbox" bind:checked={value} aria-label={label} {onchange} />
{:else if typeof value === 'number'}
  <input type="number" step="any" bind:value aria-label={label} {onchange} class="wide" />
{:else}
  <input bind:value aria-label={label} {onchange} size="48" />
{/if}

<style>
  .wide {
    width: 8.5rem;
  }
</style>
