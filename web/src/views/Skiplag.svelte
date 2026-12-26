<script lang="ts">
  import Panel from '../components/Panel.svelte';
  import GatewayTripsPanel from './skiplag/GatewayTripsPanel.svelte';
  import HiddenCityFaresPanel from './skiplag/HiddenCityFaresPanel.svelte';
  import ThrowawaysPanel from './skiplag/ThrowawaysPanel.svelte';
</script>

<div class="layout">
  <HiddenCityFaresPanel />
  <ThrowawaysPanel />
  <GatewayTripsPanel />
  <Panel title="risks">
    <ul>
      <li>Carry-on only. Checked bags travel to the ticketed destination.</li>
      <li>One-way only. Skipping a segment cancels every later segment on the same ticket.</li>
      <li>A schedule change or rebooking can route you past the layover city.</li>
      <li>
        Airlines forbid this in their contract of carriage and can close loyalty accounts over
        repeat use.
      </li>
      <li>
        Two separate tickets carry no protection. A missed connection at a gateway is at your cost.
      </li>
      <li>
        Hidden-city prices come from Skiplagged and are confirmed on its site at booking time.
      </li>
      <li>
        Skipping the return of a throwaway round trip breaks the same contract terms, and the
        outbound must be flown first.
      </li>
    </ul>
  </Panel>
</div>

<style>
  .layout {
    display: grid;
    grid-template-rows: minmax(0, 1fr) minmax(0, 0.8fr) minmax(5rem, auto) auto;
    gap: var(--gap);
    height: 100%;
  }
  @media (max-width: 1000px) {
    .layout {
      grid-template-rows: auto;
      height: auto;
    }
  }
  ul {
    margin: 0;
    padding-left: 1.4rem;
    color: var(--dim);
  }
</style>
