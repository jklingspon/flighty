<script lang="ts">
  import { send } from '../lib/api';
  import type { Attempt } from '../lib/attempt.svelte';
  import type { Fare } from '../lib/types';

  let { fare, checking, onqueued }: { fare: Fare; checking: Attempt; onqueued?: () => void } =
    $props();

  function check(): Promise<boolean> {
    return checking.run(async () => {
      await send('POST', 'fare/check', fare);
      onqueued?.();
    });
  }
</script>

<button class="link" onclick={check}>check</button>
