<script lang="ts">
  import BestNowPanel from './feed/BestNowPanel.svelte';
  import CollapsesPanel from './feed/CollapsesPanel.svelte';
  import DealsPanel from './feed/DealsPanel.svelte';
  import HiddenCityPanel from './feed/HiddenCityPanel.svelte';
  import PublishedDealsPanel from './feed/PublishedDealsPanel.svelte';
  import WatchedTripsPanel from './feed/WatchedTripsPanel.svelte';
</script>

<div class="layout">
  <div class="main">
    <DealsPanel />
    <BestNowPanel />
  </div>
  <div class="side">
    <CollapsesPanel />
    <WatchedTripsPanel />
    <PublishedDealsPanel />
    <HiddenCityPanel />
  </div>
</div>

<style>
  .layout {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(24rem, 0.32fr);
    gap: calc(1.6 * var(--gap));
    height: 100%;
  }
  .main,
  .side {
    display: grid;
    gap: var(--gap);
    min-height: 0;
  }
  .main {
    grid-template-rows: repeat(2, minmax(0, 1fr));
  }
  .side {
    grid-template-rows: repeat(4, minmax(0, 1fr));
  }
  @media (max-width: 1450px) {
    .layout {
      grid-template-columns: minmax(0, 1fr);
      height: auto;
    }
    .main {
      grid-template-rows: repeat(2, 27rem);
    }
    .side {
      grid-template-columns: repeat(2, minmax(0, 1fr));
      grid-template-rows: repeat(2, 17rem);
    }
  }
  @media (max-width: 800px) {
    .side {
      grid-template-columns: minmax(0, 1fr);
      grid-template-rows: repeat(4, 17rem);
    }
  }
</style>
