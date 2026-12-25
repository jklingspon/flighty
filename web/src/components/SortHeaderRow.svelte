<script lang="ts" generics="Row">
  import SortHeader from './SortHeader.svelte';
  import type { Column, Sort } from '../lib/sort.svelte';

  let {
    sort,
    columns,
    actionColumns = 0,
  }: { sort: Sort<Row>; columns: Column<Row>[]; actionColumns?: number } = $props();
</script>

<tr>
  {#each columns as column (column.label)}
    <SortHeader {sort} {column} />
  {/each}
  {#each { length: actionColumns }, position (position)}
    <th scope="col"></th>
  {/each}
</tr>
