<script lang="ts" generics="Row">
  import SortHeader from './SortHeader.svelte';
  import type { HeaderCell, Sort } from '../lib/sort.svelte';

  let {
    sort,
    columns,
    actionColumns = 0,
  }: { sort: Sort<Row>; columns: HeaderCell<Row>[]; actionColumns?: number } = $props();

  const cells = $derived(columns.map((cell) => (Array.isArray(cell) ? cell : [cell])));
</script>

<tr>
  {#each cells as stacked (stacked[0].label)}
    <SortHeader {sort} columns={stacked} />
  {/each}
  {#each { length: actionColumns }, position (position)}
    <th scope="col"></th>
  {/each}
</tr>
