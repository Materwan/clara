<script lang="ts">
  import Icon from './Icon.svelte';

  // The « N % of the context » badge of the chat header. A click opens what filled the context of the last reply: a
  // popover under the badge, a bottom sheet on a phone. The native popover gives Escape, the click outside and the focus.
  type Part = 'instructions' | 'tools' | 'skills' | 'summary' | 'messages';
  type Breakdown = {
    model: string; window: number; assumed: boolean; total: number; changed: boolean;
    parts: Record<Part, number>; tools: string[]; skills: string[];
  };
  let { context, busy, onSummarise }: {
    context: { tokens: number; window: number; percent: number; assumed: boolean; breakdown?: Breakdown | null };
    busy: boolean;
    onSummarise: () => void;
  } = $props();

  const ROWS: [Part, string][] = [
    ['instructions', 'Instructions'], ['tools', 'Tools'], ['skills', 'Skills'], ['summary', 'Summary'],
    ['messages', 'Messages and tool results'],
  ];
  const last = $derived(context.breakdown);
  const percent = $derived(context.percent);
  const count = (n: number): string => n.toLocaleString();

  let trigger = $state<HTMLButtonElement>();
  let panel = $state<HTMLDivElement>();
  function place(): void {
    const box = trigger?.getBoundingClientRect();
    if (!box || !panel) return;
    panel.style.setProperty('--top', `${box.bottom + 6}px`);
    panel.style.setProperty('--right', `${Math.max(8, document.documentElement.clientWidth - box.right)}px`);
  }
</script>

<button bind:this={trigger} type="button" class="ghost context badge" class:hot={percent >= 80} popovertarget="context-panel"
  aria-label={`${percent}% of the context: show what fills it`} title={`${count(context.tokens)} of ${count(context.window)}${context.assumed ? ' (assumed)' : ''} tokens`}>
  <svg class="ring" viewBox="0 0 36 36" width="22" height="22" aria-hidden="true">
    <circle class="track" cx="18" cy="18" r="15" pathLength="100" />
    <circle class="fill" cx="18" cy="18" r="15" pathLength="100" stroke-dasharray={`${Math.max(0, Math.min(100, percent))} 100`} />
  </svg>
  <span>{percent}%<span class="label">{' of the context'}</span></span>
</button>

<div bind:this={panel} id="context-panel" class="context-panel" popover="auto" role="dialog" aria-labelledby="context-title" onbeforetoggle={place}>
  <div class="top">
    <h2 id="context-title">Context of the last reply</h2>
    <!-- svelte-ignore a11y_autofocus -->
    <button type="button" class="ghost icon-btn" aria-label="Close" autofocus popovertarget="context-panel" popovertargetaction="hide"><Icon name="close" size={16} /></button>
  </div>
  {#if last}
    <p class="muted small">The prompt of the last reply, not the whole conversation: {count(last.total)} of {count(last.window)}{last.assumed ? ' (assumed)' : ''} tokens, {last.model}.</p>
    {#if last.changed}<p class="small warn">The model changed since that reply: these are its model and window.</p>{/if}
    <ul>
      {#each ROWS as [part, label]}
        {@const names = part === 'tools' ? last.tools : part === 'skills' ? last.skills : null}
        <li>
          {#if names?.length}
            <details>
              <summary><span>{label} ({names.length})</span><span>about {count(last.parts[part])}</span></summary>
              <p class="names small muted">{names.join(', ')}</p>
            </details>
          {:else}
            <div class="line"><span>{label}{names ? ' (0)' : ''}</span><span>about {count(last.parts[part])}</span></div>
          {/if}
          {#if part === 'summary'}{@render summarise()}{/if}
        </li>
      {/each}
    </ul>
  {:else}
    <p class="muted small">Not available for this conversation until the next reply.</p>
    {@render summarise()}
  {/if}
</div>

{#snippet summarise()}
  <button type="button" class="small" disabled={busy} title="Summarise the conversation to free the context" onclick={() => { panel?.hidePopover(); onSummarise(); }}>
    <Icon name="compress" size={14} /> Summarise
  </button>
{/snippet}

<style>
  .badge { flex: none; border-color: transparent; font-weight: 400; }
  .badge.hot { font-weight: 650; }
  .context-panel {
    position: fixed; inset: var(--top, 60px) var(--right, 8px) auto auto; margin: 0; width: min(340px, calc(100vw - 1rem));
    max-height: calc(100dvh - var(--top, 60px) - 8px); overflow-y: auto; padding: var(--sp-12) var(--sp-16) var(--sp-16);
    border: 1px solid var(--line-strong); border-radius: var(--r-lg); background: var(--raised); color: var(--text); box-shadow: var(--shadow-lg);
  }
  .top { display: flex; align-items: center; justify-content: space-between; gap: var(--sp-8); }
  h2 { margin: 0; font-size: var(--fs-lg); }
  p { margin: var(--sp-4) 0 var(--sp-8); }
  ul { list-style: none; margin: 0; padding: 0; font-variant-numeric: tabular-nums; }
  li { border-top: 1px solid var(--line); padding: var(--sp-8) 0; }
  .line, summary { display: flex; justify-content: space-between; gap: var(--sp-12); min-height: 24px; align-items: center; }
  summary { cursor: pointer; list-style: none; }
  summary > span:first-child::before { content: '▸ '; color: var(--muted); }
  details[open] summary > span:first-child::before { content: '▾ '; }
  .names { margin: var(--sp-4) 0 0; overflow-wrap: anywhere; }
  li button { margin-top: var(--sp-4); }
  @media (max-width: 600px) {
    .context-panel {
      inset: auto 0 0 0; width: 100%; max-width: 100%; max-height: 80dvh; border-width: 1px 0 0;
      border-radius: var(--r-lg) var(--r-lg) 0 0; padding-bottom: calc(var(--sp-16) + var(--safe-b));
    }
    .context-panel::backdrop { background: var(--scrim); }
    summary, .line, li button { min-height: 36px; }
  }
</style>
