<script lang="ts">
  import { send } from '../lib/api';
  import type { Fare } from '../lib/types';

  let { fare, onqueued }: { fare: Fare; onqueued?: () => void } = $props();

  async function check(): Promise<void> {
    await send('POST', 'fare/check', fare);
    onqueued?.();
  }
</script>

<button class="link" onclick={check}>check</button>
