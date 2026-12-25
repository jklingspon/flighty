<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import Panel from '../../components/Panel.svelte';
  import SortHeaderRow from '../../components/SortHeaderRow.svelte';
  import { get } from '../../lib/api';
  import { age, layovers, percent, routeLabel, shortDate, usd } from '../../lib/format';
  import { skiplaggedLink } from '../../lib/links';
  import { createQuery } from '../../lib/refresh.svelte';
  import { createSort, type Column } from '../../lib/sort.svelte';
  import type { HiddenCityFare } from '../../lib/types';

  const SAVING_COLUMN: Column<HiddenCityFare> = {
    label: 'saving',
    value: (fare) => -fare.saving,
    numeric: true,
  };
  const COLUMNS: Column<HiddenCityFare>[] = [
    { label: 'you fly', value: (fare) => fare.origin + fare.hidden_destination },
    { label: 'city', value: (fare) => fare.city },
    { label: 'ticketed to', value: (fare) => fare.ticketed_destination },
    { label: 'depart', value: (fare) => fare.depart_date },
    { label: 'price', value: (fare) => fare.price, numeric: true },
    { label: 'normal', value: (fare) => fare.direct_price, numeric: true },
    SAVING_COLUMN,
    { label: 'airline', value: (fare) => fare.airline },
    { label: 'seen', value: (fare) => -fare.last_seen, numeric: true },
  ];

  const fares = createQuery<HiddenCityFare[]>([], () => get('skiplag'));
  const sort = createSort(SAVING_COLUMN);
  const sorted = $derived(sort.apply(fares.value));

  function layoverNote(fare: HiddenCityFare): string {
    return fare.via ? `via ${layovers(fare.via)}` : '';
  }
</script>

<Panel
  title="hidden-city fares"
  note="one-way tickets where you leave at the layover"
  error={fares.error}
>
  <table>
    <thead>
      <SortHeaderRow {sort} columns={COLUMNS} actionColumns={1} />
    </thead>
    <tbody>
      {#each sorted as fare (fare.id)}
        <tr>
          <td>{routeLabel(fare.origin, fare.hidden_destination)}</td>
          <td>{fare.city} <span class="dim">{fare.country}</span></td>
          <td class="notice">{fare.ticketed_destination || 'see listing'}</td>
          <td>{shortDate(fare.depart_date)}</td>
          <td class="num">{usd(fare.price)}</td>
          <td class="num dim">{usd(fare.direct_price)}</td>
          <td class="num accent">-{percent(fare.saving)}</td>
          <td>{fare.airline} <span class="dim">{layoverNote(fare)}</span></td>
          <td class="num dim">{age(fare.last_seen)}</td>
          <td><ExternalLink href={skiplaggedLink(fare)}>open</ExternalLink></td>
        </tr>
      {:else}
        <tr><td colspan="10" class="dim">No hidden-city fares found yet.</td></tr>
      {/each}
    </tbody>
  </table>
</Panel>
