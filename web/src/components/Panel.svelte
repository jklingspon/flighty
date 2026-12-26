<script lang="ts">
  import type { Snippet } from 'svelte';
  import FailureNote from './FailureNote.svelte';

  let {
    title,
    note = '',
    error = '',
    children,
    actions,
  }: {
    title: string;
    note?: string;
    error?: string;
    children: Snippet;
    actions?: Snippet;
  } = $props();
</script>

<section class="panel">
  <header>
    <h2>{title}</h2>
    {#if note}<span class="note" title={note}>{note}</span>{/if}
    {#if actions}<span class="actions">{@render actions()}</span>{/if}
  </header>
  {#if error}<p class="failure"><FailureNote message={error} /></p>{/if}
  <div class="body">{@render children()}</div>
</section>

<style>
  .panel {
    display: flex;
    flex-direction: column;
    min-height: 0;
    min-width: 0;
    border-top: 2px solid var(--rule-strong);
  }
  header {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 0.2rem 1.5ch;
    padding: 0.3rem 0 0.35rem;
  }
  h2 {
    margin: 0;
    font-size: 1rem;
    font-weight: 700;
    white-space: nowrap;
  }
  .note {
    flex: 1 1 24ch;
    min-width: 0;
    color: var(--dim);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 0.2rem 1.5ch;
    margin-left: auto;
  }
  .failure {
    margin: 0 0 0.3rem;
  }
  .body {
    min-height: 0;
    overflow: auto;
    flex: 1;
    position: relative;
  }
</style>
