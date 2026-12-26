<script lang="ts">
  import FailureNote from '../../components/FailureNote.svelte';
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import type { ChainPlan } from '../../lib/types';

  const COLUMNS = ['stop (codes, city or country)', 'min nights', 'max nights', ''];
  const NEW_STOP = { spec: '', min_nights: 2, max_nights: 5 };

  let {
    plan = $bindable(),
    message,
    failure,
    onsolve,
    onscan,
  }: {
    plan: ChainPlan;
    message: string;
    failure: string;
    onsolve: () => void;
    onscan: () => void;
  } = $props();

  function addStop(): void {
    plan.stops = [...plan.stops, { ...NEW_STOP }];
  }

  function removeStop(removed: number): void {
    plan.stops = plan.stops.filter((_, position) => position !== removed);
  }
</script>

<Panel title="chain builder" note="one-way flights through every stop and back home">
  <div class="form">
    <div class="fields">
      <label for="chain-home">home</label>
      <input id="chain-home" bind:value={plan.home} />
      <label for="chain-start">earliest departure</label>
      <input id="chain-start" type="date" bind:value={plan.start} />
      <label for="chain-end">latest return</label>
      <input id="chain-end" type="date" bind:value={plan.end} />
    </div>
    <table>
      <thead><HeaderRow labels={COLUMNS} /></thead>
      <tbody>
        {#each plan.stops as stop, position (position)}
          <tr>
            <td><input bind:value={stop.spec} size="26" aria-label="stop" /></td>
            <td>
              <input
                type="number"
                min="0"
                bind:value={stop.min_nights}
                class="narrow"
                aria-label="fewest nights"
              />
            </td>
            <td>
              <input
                type="number"
                min="0"
                bind:value={stop.max_nights}
                class="narrow"
                aria-label="most nights"
              />
            </td>
            <td><button class="warn" onclick={() => removeStop(position)}>remove</button></td>
          </tr>
        {/each}
      </tbody>
    </table>
    <div class="row">
      <button onclick={addStop}>add stop</button>
      <button class="active" onclick={onsolve}>solve</button>
      <button class="warn" onclick={onscan}>scan missing legs</button>
      <span class="notice" role="status">{message}</span>
      <FailureNote message={failure} />
    </div>
    <p class="dim">
      The solver uses one-way fares already stored. Scan missing legs queues a search for every leg
      and day in the window that has no fare yet, and the result improves as they arrive. Any
      visiting order is considered and up to 9 stops are solved exactly.
    </p>
  </div>
</Panel>

<style>
  .form {
    display: flex;
    flex-direction: column;
    gap: 0.6rem;
  }
  .fields {
    display: grid;
    grid-template-columns: max-content minmax(0, 32ch);
    gap: 0.4rem 2ch;
  }
  label {
    color: var(--dim);
  }
  .narrow {
    width: 5rem;
  }
</style>
