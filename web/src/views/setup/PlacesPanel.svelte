<script lang="ts">
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { ListEditor } from '../../lib/listEditor';
  import type { Group, GroupDraft, GroupRole } from '../../lib/types';

  const COLUMNS = ['name', 'places', 'priority', 'on', 'airports found', ''];
  const AIRPORTS_PREVIEWED = 12;
  const NORMAL_WEIGHT = 2;
  const PRIORITIES = [
    { weight: 0.5, name: 'rarely' },
    { weight: 1, name: 'low' },
    { weight: NORMAL_WEIGHT, name: 'normal' },
    { weight: 3, name: 'high' },
    { weight: 5, name: 'top' },
  ];

  let {
    role,
    title,
    note,
    example,
    groups = $bindable(),
    onreport,
  }: {
    role: GroupRole;
    title: string;
    note: string;
    example: string;
    groups: Group[];
    onreport: (outcome: string) => void;
  } = $props();

  let draft = $state(emptyDraft());

  const editor = new ListEditor('groups', acceptGroups, (outcome) => onreport(outcome));

  const ownGroups = $derived(groups.filter((group) => group.role === role));

  function emptyDraft(): GroupDraft {
    return { id: null, name: '', role, spec: '', weight: NORMAL_WEIGHT, enabled: true };
  }

  function priorityChoices(weight: number) {
    const isListed = PRIORITIES.some((priority) => priority.weight === weight);
    return isListed ? PRIORITIES : [...PRIORITIES, { weight, name: `custom ${weight}` }];
  }

  function airportPreview(group: Group): string {
    const previewed = group.airports.slice(0, AIRPORTS_PREVIEWED).join(' ');
    const hiddenCount = group.airports.length - AIRPORTS_PREVIEWED;
    return hiddenCount > 0 ? `${previewed} +${hiddenCount}` : previewed;
  }

  function acceptGroups(saved: Group[]): void {
    groups = saved;
  }

  async function addGroup(): Promise<void> {
    const isAdded = await editor.add(draft);
    if (isAdded) draft = emptyDraft();
  }
</script>

{#snippet fields(group: Group | GroupDraft, save?: () => Promise<boolean>)}
  <td>
    <input
      bind:value={group.name}
      size="22"
      placeholder="name"
      aria-label="group name"
      onchange={save}
    />
  </td>
  <td>
    <input
      bind:value={group.spec}
      size="34"
      placeholder={example}
      aria-label="places"
      onchange={save}
    />
  </td>
  <td>
    <select bind:value={group.weight} aria-label="priority" onchange={save}>
      {#each priorityChoices(group.weight) as priority (priority.weight)}
        <option value={priority.weight}>{priority.name}</option>
      {/each}
    </select>
  </td>
  <td>
    <input type="checkbox" bind:checked={group.enabled} aria-label="enabled" onchange={save} />
  </td>
{/snippet}

<Panel {title} {note} error={editor.failure}>
  <table>
    <thead><HeaderRow labels={COLUMNS} /></thead>
    <tbody>
      {#each ownGroups as group (group.id)}
        <tr>
          {@render fields(group, () => editor.save(group))}
          <td class="dim airports">
            {group.airports.length}: {airportPreview(group)}
            {#if group.unresolved.length}
              <span class="bad">not recognised: {group.unresolved.join(', ')}</span>
            {/if}
          </td>
          <td><button class="warn" onclick={() => editor.remove(group)}>remove</button></td>
        </tr>
      {/each}
      <tr class="draft">
        {@render fields(draft)}
        <td class="dim">fill in a name and places, then add</td>
        <td><button class="active" onclick={addGroup}>add</button></td>
      </tr>
    </tbody>
  </table>
</Panel>

<style>
  .airports {
    white-space: normal;
  }
  .draft td {
    border-bottom: none;
    padding-top: 0.5rem;
  }
</style>
