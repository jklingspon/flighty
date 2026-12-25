<script lang="ts">
  let { labels, numeric = [] }: { labels: string[]; numeric?: string[] } = $props();
</script>

<tr>
  {#each labels as label, position (position)}
    <th scope="col" class={{ num: numeric.includes(label) }}>{label}</th>
  {/each}
</tr>
