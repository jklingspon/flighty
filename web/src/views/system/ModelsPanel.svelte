<script lang="ts">
  import Panel from '../../components/Panel.svelte';
  import { age } from '../../lib/format';
  import type { DistancePrior, TimingModel } from '../../lib/types';

  const ERROR_DECIMALS = 3;
  const PRIOR_DECIMALS = 2;

  let { models, priors }: { models: TimingModel[]; priors: DistancePrior[] } = $props();
</script>

<Panel title="models" note="error is the mean absolute log-price error on held-out recent data">
  {#each models as model (model.trained_at)}
    <div>
      timing model {age(model.trained_at)} ago, {model.rows.toLocaleString()} rows, error
      <span class="accent">{model.mae_model.toFixed(ERROR_DECIMALS)}</span>
      <span class="dim">
        against {model.mae_baseline.toFixed(ERROR_DECIMALS)} for the route median alone
      </span>
    </div>
  {:else}
    <div class="dim">Timing model not trained yet.</div>
  {/each}
  {#each priors as prior (prior.kind)}
    <div class="dim">
      distance prior {prior.kind}: slope {prior.slope.toFixed(PRIOR_DECIMALS)}, sigma
      {prior.sigma.toFixed(PRIOR_DECIMALS)}, {prior.n} routes
    </div>
  {:else}
    <div class="dim">Distance prior uses built-in defaults until 30 routes have history.</div>
  {/each}
</Panel>
