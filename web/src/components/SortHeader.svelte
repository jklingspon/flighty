<script lang="ts" generics="Row">
  import type { Column, Sort } from '../lib/sort.svelte';

  let { sort, columns }: { sort: Sort<Row>; columns: Column<Row>[] } = $props();

  const direction = $derived(
    columns.map(sort.direction).find((found) => found !== 'none') ?? 'none',
  );
</script>

<th class={{ num: columns[0].numeric }} scope="col" aria-sort={direction}>
  {#each columns as column (column.label)}
    <button onclick={() => sort.toggle(column)}>{column.label}{sort.marker(column)}</button>
  {/each}
</th>

<style>
  button {
    display: block;
    width: 100%;
    padding: 0;
    color: inherit;
    background: none;
    text-align: inherit;
    user-select: none;
  }
  button + button {
    font-size: 0.92em;
  }
  button:hover {
    color: var(--ink);
  }
  button:focus-visible {
    outline-offset: -1px;
  }
</style>
