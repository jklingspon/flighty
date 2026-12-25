<script lang="ts" generics="Value">
  import ButtonGroup from './ButtonGroup.svelte';

  let {
    label,
    options,
    selected = $bindable(),
  }: { label: string; options: { value: Value; label: string }[]; selected: Value } = $props();
</script>

<ButtonGroup {label}>
  {#each options as option (option.label)}
    <button
      class={{ active: selected === option.value }}
      aria-pressed={selected === option.value}
      onclick={() => (selected = option.value)}
    >
      {option.label}
    </button>
  {/each}
</ButtonGroup>
