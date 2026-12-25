<script lang="ts" generics="Value">
  let {
    options,
    selected = $bindable(),
  }: { options: { value: Value; label: string }[]; selected: Value } = $props();
</script>

{#each options as option (option.label)}
  <button
    class={{ active: selected === option.value }}
    aria-pressed={selected === option.value}
    onclick={() => (selected = option.value)}
  >
    {option.label}
  </button>
{/each}
