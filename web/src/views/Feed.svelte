<script lang="ts">
  import BestNowPanel from './feed/BestNowPanel.svelte';
  import CollapsesPanel from './feed/CollapsesPanel.svelte';
  import DealsPanel from './feed/DealsPanel.svelte';
  import HiddenCityPanel from './feed/HiddenCityPanel.svelte';
  import PublishedDealsPanel from './feed/PublishedDealsPanel.svelte';
  import WatchedTripsPanel from './feed/WatchedTripsPanel.svelte';
</script>

<div class="layout">
  <div class="board">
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
</div>

<style>
  .layout {
    display: grid;
    grid-template-rows: auto minmax(0, 1fr);
    gap: var(--gap);
    height: 100%;
  }
  .board {
    display: grid;
    grid-template-rows: minmax(0, 1fr) 16rem;
    gap: var(--gap);
    min-height: 0;
  }
  .main {
    display: grid;
    grid-template-rows: minmax(0, 1fr) minmax(0, 1.4fr);
    gap: var(--gap);
    min-height: 0;
  }
  .side {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr)) minmax(0, 1.2fr) minmax(0, 0.7fr);
    gap: var(--gap);
    min-height: 0;
  }
  @media (min-width: 1700px) {
    .board {
      grid-template-columns: minmax(0, 1fr) 30rem;
      grid-template-rows: minmax(0, 1fr);
    }
    .side {
      grid-template-columns: minmax(0, 1fr);
      grid-template-rows: repeat(4, minmax(0, 1fr));
    }
  }
  @media (max-width: 1000px) {
    .layout {
      height: auto;
    }
    .board {
      grid-template-rows: auto;
    }
    .side {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
