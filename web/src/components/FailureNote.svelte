<script lang="ts">
  let { message }: { message: string } = $props();
</script>

{#if message}<span class="bad" role="alert">{message}</span>{/if}
