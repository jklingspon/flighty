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
    {#if note}<span class="note">{note}</span>{/if}
    <span class="spacer"></span>
    {#if actions}<span class="actions">{@render actions()}</span>{/if}
  </header>
  {#if error}<p class="failure"><FailureNote message={error} /></p>{/if}
  <div class="body">{@render children()}</div>
</section>

<style>
  .panel {
    position: relative;
    border: 1px solid var(--rule);
    display: flex;
    flex-direction: column;
    min-height: 0;
    min-width: 0;
    padding: 0.95rem 1.5ch 0.5rem;
    margin-top: 0.7em;
  }
  header {
    position: absolute;
    top: -0.75em;
    left: 1ch;
    right: 1ch;
    display: flex;
    align-items: baseline;
    line-height: 1.5;
  }
  h2,
  .note,
  .actions {
    background: var(--page);
    padding: 0 1ch;
    white-space: nowrap;
  }
  h2 {
    margin: 0;
    font-size: 1rem;
    font-weight: 700;
    color: var(--accent);
  }
  .note {
    color: var(--dim);
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    padding-left: 0;
  }
  .spacer {
    flex: 1 1 2ch;
    min-width: 2ch;
  }
  .actions {
    display: flex;
    gap: 1ch;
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
