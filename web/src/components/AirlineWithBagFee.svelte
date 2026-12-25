<script lang="ts">
  import { bagNote } from '../lib/format';

  let { airline, bagFee }: { airline: string; bagFee: number } = $props();
</script>

{airline} <span class="notice">{bagNote(bagFee)}</span>
