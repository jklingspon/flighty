<script lang="ts" generics="Row">
  import type { Column, Sort } from '../lib/sort.svelte';

  let { sort, column }: { sort: Sort<Row>; column: Column<Row> } = $props();
</script>

<th class={{ num: column.numeric }} scope="col" aria-sort={sort.direction(column)}>
  <button onclick={() => sort.toggle(column)}>{column.label}{sort.marker(column)}</button>
</th>

<style>
  button {
    display: block;
    width: 100%;
    color: inherit;
    text-align: inherit;
    user-select: none;
  }
  button::before,
  button::after {
    content: none;
  }
  button:hover {
    color: var(--ink);
  }
  button:focus-visible {
    outline-offset: -1px;
  }
</style>
