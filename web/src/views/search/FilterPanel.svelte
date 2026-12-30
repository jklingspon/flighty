<script lang="ts">
  import ButtonGroup from '../../components/ButtonGroup.svelte';
  import Panel from '../../components/Panel.svelte';
  import { isoDaysFromNow } from '../../lib/dates';
  import { toggleWeekday, WEEKDAYS, type FareFilter } from '../../lib/fareFilter';
  import { clockAt, tripKindName } from '../../lib/format';

  const PERIODS = [
    { label: '1 month', days: 30 },
    { label: '3 months', days: 91 },
    { label: '6 months', days: 182 },
  ];
  const STOPS = [
    { value: null, label: 'any' },
    { value: 0, label: 'nonstop' },
    { value: 1, label: '1 or fewer' },
  ];

  let {
    filter = $bindable(),
    groupNames,
    searching,
    googlePausedUntil,
    message,
    failure,
    onapply,
    onclear,
    onsearch,
  }: {
    filter: FareFilter;
    groupNames: string[];
    searching: number;
    googlePausedUntil: number;
    message: string;
    failure: string;
    onapply: () => void;
    onclear: () => void;
    onsearch: () => void;
  } = $props();

  const status = $derived.by(() => {
    if (!searching) return message;
    if (!googlePausedUntil) return `${searching} live searches under way`;
    return `${searching} searches left, Google is paused until ${clockAt(googlePausedUntil)}`;
  });

  function isPeriod(days: number): boolean {
    return !filter.depart_from && filter.depart_to === isoDaysFromNow(days);
  }

  function choosePeriod(days: number): void {
    filter.depart_from = '';
    filter.depart_to = isoDaysFromNow(days);
    onapply();
  }

  function chooseWeekday(day: string): void {
    filter.weekdays = toggleWeekday(filter.weekdays, day);
    onapply();
  }

  function submit(event: SubmitEvent): void {
    event.preventDefault();
    onapply();
  }
</script>

<Panel
  title="search"
  note="stored fares, with departures in the local time of the airport"
  error={failure}
>
  {#snippet actions()}
    <span class="notice" role="status">
      {status}
    </span>
    <button onclick={onclear}>clear</button>
    <button
      class="active"
      disabled={!filter.destinations.trim()}
      title="ask Kiwi and Google for these places and dates now, which needs a destination"
      onclick={onsearch}
    >
      search live
    </button>
  {/snippet}
  <form onsubmit={submit} onchange={onapply}>
    <label>
      from
      <input
        bind:value={filter.origins}
        size="18"
        placeholder="all your airports"
        list="group-names"
      />
    </label>
    <label>
      to
      <input
        bind:value={filter.destinations}
        size="26"
        placeholder="anywhere, or Japan, SEA"
        list="group-names"
      />
    </label>
    <datalist id="group-names">
      {#each groupNames as name (name)}<option value={name}></option>{/each}
    </datalist>
    <label>
      trip
      <select bind:value={filter.trip}>
        <option value="rt">{tripKindName('rt')}</option>
        <option value="ow">{tripKindName('ow')}</option>
        <option value="any">either</option>
      </select>
    </label>
    <div class="field">
      <span>leaving between</span>
      <span class="pair">
        <input type="date" bind:value={filter.depart_from} aria-label="earliest departure" />
        <input type="date" bind:value={filter.depart_to} aria-label="latest departure" />
      </span>
    </div>
    <div class="field">
      <span>or within the next</span>
      <ButtonGroup label="departure period">
        {#each PERIODS as period (period.days)}
          <button
            type="button"
            class={{ active: isPeriod(period.days) }}
            aria-pressed={isPeriod(period.days)}
            onclick={() => choosePeriod(period.days)}
          >
            {period.label}
          </button>
        {/each}
      </ButtonGroup>
    </div>
    <div class="field">
      <span>nights</span>
      <span class="pair">
        <input
          type="number"
          min="0"
          bind:value={filter.min_nights}
          placeholder="from"
          aria-label="fewest nights"
          disabled={filter.trip === 'ow'}
        />
        <input
          type="number"
          min="0"
          bind:value={filter.max_nights}
          placeholder="to"
          aria-label="most nights"
          disabled={filter.trip === 'ow'}
        />
      </span>
    </div>
    <label>
      price up to
      <input type="number" min="1" bind:value={filter.max_price} placeholder="$" />
    </label>
    <label>
      stops
      <select bind:value={filter.max_stops}>
        {#each STOPS as option (option.label)}
          <option value={option.value}>{option.label}</option>
        {/each}
      </select>
    </label>
    <label>
      hours out
      <input type="number" min="1" bind:value={filter.max_hours} placeholder="up to" />
    </label>
    <div class="field">
      <span>leaving on</span>
      <ButtonGroup label="departure weekdays">
        {#each WEEKDAYS as day (day)}
          <button
            type="button"
            class={{ active: filter.weekdays.includes(day) }}
            aria-pressed={filter.weekdays.includes(day)}
            onclick={() => chooseWeekday(day)}
          >
            {day}
          </button>
        {/each}
      </ButtonGroup>
    </div>
  </form>
</Panel>

<style>
  form {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-start;
    gap: 0.6rem 2.5ch;
    padding-bottom: 0.2rem;
  }
  label,
  .field {
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
    color: var(--dim);
  }
  .pair {
    display: flex;
    gap: 1ch;
  }
  input[type='number'] {
    width: 5.5rem;
  }
</style>
