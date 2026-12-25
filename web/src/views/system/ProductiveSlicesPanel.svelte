<script lang="ts">
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { age, percent } from '../../lib/format';
  import type { ScanArm } from '../../lib/types';

  const COLUMNS = ['slice', 'runs', 'hits', 'rate', 'last'];
  const NUMERIC_COLUMNS = ['runs', 'hits', 'rate', 'last'];

  let { arms }: { arms: ScanArm[] } = $props();

  function hitRate(arm: ScanArm): string {
    return percent(arm.alpha / (arm.alpha + arm.beta));
  }
</script>

<Panel
  title="most productive slices"
  note="estimated chance that a request finds a deal or new low"
>
  <table>
    <thead><HeaderRow labels={COLUMNS} numeric={NUMERIC_COLUMNS} /></thead>
    <tbody>
      {#each arms as arm (arm.id)}
        <tr>
          <td>{arm.id}</td>
          <td class="num">{arm.runs}</td>
          <td class="num">{arm.hits}</td>
          <td class="num accent">{hitRate(arm)}</td>
          <td class="num dim">{age(arm.last_run)}</td>
        </tr>
      {/each}
    </tbody>
  </table>
</Panel>
