<script lang="ts">
  import { onMount } from 'svelte';
  import StatusBar from './components/StatusBar.svelte';
  import { trackDisplayScale } from './lib/display.svelte';
  import { connectLive } from './lib/live.svelte';
  import { go, hrefTo, route, startRouter, viewForDigit, VIEWS } from './lib/router.svelte';
  import Chains from './views/Chains.svelte';
  import Feed from './views/Feed.svelte';
  import Radar from './views/Radar.svelte';
  import RouteView from './views/RouteView.svelte';
  import Search from './views/Search.svelte';
  import Setup from './views/Setup.svelte';
  import Skiplag from './views/Skiplag.svelte';
  import System from './views/System.svelte';

  const TYPING_TAGS = ['INPUT', 'SELECT', 'TEXTAREA'];

  function isTyping(event: KeyboardEvent): boolean {
    return event.target instanceof HTMLElement && TYPING_TAGS.includes(event.target.tagName);
  }

  function hasModifier(event: KeyboardEvent): boolean {
    return event.ctrlKey || event.metaKey || event.altKey;
  }

  function switchViewByDigit(event: KeyboardEvent): void {
    if (isTyping(event) || hasModifier(event)) return;
    const view = viewForDigit(event.key);
    if (view) go(view);
  }

  onMount(() => {
    const stops = [startRouter(), connectLive(), trackDisplayScale()];
    return () => {
      stops.forEach((stop) => stop());
    };
  });
</script>

<svelte:window onkeydown={switchViewByDigit} />

<div class="shell">
  <header>
    <span class="brand">flighty</span>
    <nav>
      {#each VIEWS as view, position (view)}
        <a
          href={hrefTo(view)}
          class={{ active: route.view === view }}
          aria-current={route.view === view ? 'page' : undefined}
        >
          {position + 1}:{view}
        </a>
      {/each}
    </nav>
  </header>
  <main>
    {#if route.view === 'feed'}
      <Feed />
    {:else if route.view === 'search'}
      {#key route.args[0]}
        <Search query={route.args[0] ?? ''} />
      {/key}
    {:else if route.view === 'radar'}
      <Radar />
    {:else if route.view === 'route'}
      {#key route.args.join('/')}
        <RouteView origin={route.args[0] ?? ''} destination={route.args[1] ?? ''} />
      {/key}
    {:else if route.view === 'chains'}
      <Chains />
    {:else if route.view === 'skiplag'}
      <Skiplag />
    {:else if route.view === 'setup'}
      <Setup />
    {:else}
      <System />
    {/if}
  </main>
  <StatusBar />
</div>

<style>
  .shell {
    display: flex;
    flex-direction: column;
    height: 100vh;
  }
  header {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 0.1rem 3ch;
    padding: 0.35rem 2ch;
  }
  .brand {
    font-weight: 700;
    color: var(--accent);
  }
  nav {
    display: flex;
    flex-wrap: wrap;
    gap: 0 2ch;
  }
  nav a {
    color: var(--dim);
    text-decoration: none;
    white-space: nowrap;
  }
  nav a:hover,
  nav a:focus-visible {
    color: var(--accent);
  }
  nav a.active {
    padding: 0 1ch;
    color: var(--page);
    background: var(--accent);
  }
  main {
    flex: 1;
    min-height: 0;
    padding: 0.3rem 2ch 0.9rem;
    overflow: auto;
  }
</style>
