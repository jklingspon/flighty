<script lang="ts">
  import { percent } from '../lib/format';
  import { clamp } from '../lib/math';

  const METER_CELLS = 10;
  const METER_CELL = '|';

  let {
    label,
    value,
    tone = '',
    share = null,
  }: { label: string; value: string | number; tone?: string; share?: number | null } = $props();

  const filledCells = $derived(Math.round(clamp(share ?? 0, 0, 1) * METER_CELLS));
  const filled = $derived(METER_CELL.repeat(filledCells));
  const empty = $derived(METER_CELL.repeat(METER_CELLS - filledCells));
</script>

<span class="stat">
  <span class="label">{label}</span>
  <span class={tone}>{value}</span>
  {#if share !== null}
    <span class="meter" title={percent(share)}>
      <span class="filled">{filled}</span>{empty}
    </span>
  {/if}
</span>

<style>
  .stat {
    white-space: nowrap;
  }
  .label {
    color: var(--dim);
  }
  .meter {
    color: var(--faint);
    letter-spacing: -0.1ch;
  }
  .filled {
    color: var(--ink);
  }
</style>
