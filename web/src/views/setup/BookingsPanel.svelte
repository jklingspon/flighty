<script lang="ts">
  import ExternalLink from '../../components/ExternalLink.svelte';
  import HeaderRow from '../../components/HeaderRow.svelte';
  import Panel from '../../components/Panel.svelte';
  import { get, loadFailure } from '../../lib/api';
  import { createAttempt } from '../../lib/attempt.svelte';
  import { age, dateRange, routeLabel, usd } from '../../lib/format';
  import { ListEditor } from '../../lib/listEditor';
  import type { Booking } from '../../lib/types';

  const COLUMNS = [
    'name',
    'route',
    'dates (blank return is one way)',
    'cabin',
    'airline',
    'paid',
    'cheapest now',
    'same airline now',
    'free cancellation',
    '',
  ];
  const CABINS = [
    { value: 'economy', label: 'economy' },
    { value: 'premium_economy', label: 'premium economy' },
    { value: 'business', label: 'business' },
    { value: 'first', label: 'first' },
  ];

  let { onreport }: { onreport: (outcome: string) => void } = $props();

  let bookings = $state<Booking[]>([]);
  let draft = $state(emptyBooking());

  const loading = createAttempt(loadFailure);
  const editor = new ListEditor('bookings', acceptBookings, (outcome) => onreport(outcome));

  function emptyBooking() {
    return {
      name: '',
      origin: '',
      destination: '',
      depart_date: '',
      return_date: '',
      cabin: 'economy',
      carrier: '',
      paid: 500,
    };
  }

  function acceptBookings(stored: Booking[]): void {
    bookings = stored;
  }

  function cabinName(cabin: string): string {
    return CABINS.find((choice) => choice.value === cabin)?.label ?? cabin;
  }

  function cancellation(booking: Booking): string {
    return booking.hours_to_cancel ? `${booking.hours_to_cancel}h left` : 'none';
  }

  async function addBooking(): Promise<void> {
    const isAdded = await editor.add(draft);
    if (isAdded) draft = emptyBooking();
  }

  void loading.run(async () => {
    acceptBookings(await get<Booking[]>('bookings'));
  });
</script>

<Panel
  title="booked trips"
  note="add a trip as soon as it is bought, and an alert is sent when its fare falls by $25"
  error={loading.failure || editor.failure}
>
  <table>
    <thead><HeaderRow labels={COLUMNS} /></thead>
    <tbody>
      {#each bookings as booking (booking.id)}
        <tr>
          <td>{booking.name}</td>
          <td>{routeLabel(booking.origin, booking.destination)}</td>
          <td>{dateRange(booking)}</td>
          <td>{cabinName(booking.cabin)}</td>
          <td>{booking.airline || 'any'}</td>
          <td>{usd(booking.paid)}</td>
          <td>
            {#if booking.checked_at}
              <ExternalLink href={booking.link}>{usd(booking.price)}</ExternalLink>
              <span class="dim">{booking.price_airline}, {age(booking.checked_at)} ago</span>
            {:else}
              <span class="dim">search queued</span>
            {/if}
          </td>
          <td>{usd(booking.own_price)}</td>
          <td>{cancellation(booking)}</td>
          <td><button class="warn" onclick={() => editor.remove(booking)}>remove</button></td>
        </tr>
      {/each}
      <tr class="draft">
        <td>
          <input bind:value={draft.name} size="16" placeholder="name" aria-label="booking name" />
        </td>
        <td>
          <input bind:value={draft.origin} size="4" placeholder="LAX" aria-label="booked from" />
          <span class="dim">to</span>
          <input bind:value={draft.destination} size="4" placeholder="NRT" aria-label="booked to" />
        </td>
        <td>
          <input type="date" bind:value={draft.depart_date} aria-label="booked departure" />
          <span class="dim">to</span>
          <input type="date" bind:value={draft.return_date} aria-label="booked return" />
        </td>
        <td>
          <select bind:value={draft.cabin} aria-label="booked cabin">
            {#each CABINS as cabin (cabin.value)}
              <option value={cabin.value}>{cabin.label}</option>
            {/each}
          </select>
        </td>
        <td>
          <input bind:value={draft.carrier} size="4" placeholder="DL" aria-label="airline code" />
        </td>
        <td>
          <span class="dim">$</span>
          <input
            type="number"
            min="1"
            bind:value={draft.paid}
            class="narrow"
            aria-label="price paid"
          />
        </td>
        <td colspan="3" class="dim">new booking</td>
        <td><button class="active" onclick={addBooking}>add</button></td>
      </tr>
    </tbody>
  </table>
</Panel>

<style>
  .draft td {
    border-bottom: none;
    padding-top: 0.5rem;
  }
  .narrow {
    width: 5rem;
  }
</style>
