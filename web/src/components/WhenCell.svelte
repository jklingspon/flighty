<script lang="ts">
  import { dateRange, nightsLabel } from '../lib/format';

  type Dates = { depart_date: string; return_date: string; nights: number | null };

  let { trip }: { trip: Dates } = $props();
</script>

<td>
  {dateRange(trip)}
  <div class="second">{nightsLabel(trip.nights)}</div>
</td>
