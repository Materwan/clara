<script lang="ts">
  import Icon from '../components/Icon.svelte';
  import { api } from '../lib/api';
  import type { Notification } from '../lib/notifications';
  import { live, route, toast } from '../lib/state.svelte';

  // Every notification of the last 90 days: the list on the left, the chosen one on the right (one column on a phone, the
  // chosen one is in the address: #/notifications/<id>). Seeing its detail marks it read, on every device.
  const PAGE = 100;

  let items = $state<Notification[]>([]);
  let more = $state(false);
  let loaded = $state(false);
  let failed = $state('');
  let category = $state(''); // '': all
  let extra = $state<Notification | null>(null); // the chosen one, when it is older than the list shows

  const chosen = $derived(Number(route.params.id) || 0);
  const current = $derived(items.find((item) => item.id === chosen) ?? (extra?.id === chosen ? extra : null));
  const categories = $derived([...new Map(items.map((item) => [item.category, item.category_label]))]);
  const shown = $derived(category ? items.filter((item) => item.category === category) : items);
  const days = $derived.by(() => {
    const found = new Map<string, Notification[]>();
    for (const item of shown) {
      const day = dayOf(item.created_at);
      found.set(day, [...(found.get(day) ?? []), item]);
    }
    return [...found];
  });

  function dayOf(iso: string): string {
    const date = new Date(iso);
    const today = new Date();
    const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
    if (date.toDateString() === today.toDateString()) return 'Today';
    if (date.toDateString() === yesterday.toDateString()) return 'Yesterday';
    return date.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' });
  }

  const time = (iso: string): string => new Date(iso).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });

  let loads = 0; // an older load that ends late draws nothing

  async function load(): Promise<void> {
    const mine = ++loads;
    try {
      // shortcut: a reload keeps at most 500 of what "Older" added; page them by id if anyone gets that far
      const found = await api.get('/v1/notifications', { limit: Math.min(500, Math.max(PAGE, items.length)) });
      if (mine !== loads) return;
      items = found.notifications;
      more = found.more;
      live.unread = found.unread;
      failed = '';
    } catch (error) {
      failed = (error as Error).message;
    }
    loaded = true;
  }

  async function older(): Promise<void> {
    try {
      const found = await api.get('/v1/notifications', { limit: PAGE, before: items[items.length - 1].id });
      items = [...items, ...found.notifications];
      more = found.more;
    } catch (error) {
      toast((error as Error).message, 'error');
    }
  }

  async function read(item: Notification): Promise<void> {
    item.read = true;
    try {
      live.unread = (await api.post(`/v1/notifications/${item.id}/read`)).unread ?? live.unread;
    } catch (error) {
      toast((error as Error).message, 'error');
    }
  }

  async function readAll(): Promise<void> {
    const upTo = items[0].id;
    try {
      live.unread = (await api.post('/v1/notifications/read', { up_to: upTo })).unread ?? 0;
      for (const item of items) item.read = true;
    } catch (error) {
      toast((error as Error).message, 'error');
    }
  }

  $effect(() => {
    void live.notifications;
    load();
  });

  // a link to one that is not in the list
  $effect(() => {
    const wanted = chosen;
    if (!wanted || !loaded || items.some((item) => item.id === wanted)) return;
    api
      .get('/v1/notifications', { before: wanted + 1, limit: 1 })
      .then((found) => (extra = found.notifications[0] ?? null))
      .catch(() => {});
  });

  let asked = 0;
  $effect(() => {
    // once for each one shown: a failure says so once and does not retry in a loop
    if (current && !current.read && asked !== current.id) {
      asked = current.id;
      read(current);
    }
  });

  // on a phone the detail replaces the list: take the keyboard and the screen reader with it
  let heading = $state<HTMLElement>();
  $effect(() => {
    if (chosen && matchMedia('(max-width: 860px)').matches) heading?.focus();
  });
</script>

<div class="page stack">
  <div class="row" class:detail-open={chosen}>
    <div class="chips" role="group" aria-label="Category">
      {#if categories.length > 1}
        <button type="button" class="small toggle" aria-pressed={!category} onclick={() => (category = '')}>All</button>
        {#each categories as [id, label] (id)}
          <button type="button" class="small toggle" aria-pressed={category === id} onclick={() => (category = id)}>{label}</button>
        {/each}
      {/if}
    </div>
    <button type="button" class="small push" disabled={!live.unread || !items.length} onclick={readAll}>Mark all read</button>
  </div>

  {#if failed}<p class="danger" role="alert">{failed}</p>{/if}

  {#if !loaded}
    <p class="empty">Loading…</p>
  {:else if !items.length && !failed}
    <p class="empty">No notification in the last 90 days.</p>
  {:else}
    <div class="split notifications" class:detail-open={chosen}>
      <div class="panel list">
        {#each days as [day, group] (day)}
          <h2>{day}</h2>
          <ul>
            {#each group as item (item.id)}
              <li>
                <a href={`#/notifications/${item.id}`} class:unread={!item.read} aria-current={item.id === chosen ? 'true' : undefined}>
                  <span class="mark-unread" aria-hidden="true"></span>
                  <span class="about">
                    <span class="muted small">{item.category_label} · {time(item.created_at)}</span>
                    <span class="name">{item.title || item.text}</span>
                    {#if !item.read}<span class="sr-only">Unread</span>{/if}
                  </span>
                </a>
              </li>
            {/each}
          </ul>
        {/each}
        {#if more}<button type="button" class="small" onclick={older}>Older</button>{/if}
      </div>
      <article class="panel detail">
        {#if current}
          <a class="back" href="#/notifications"><Icon name="back" size={16} />All notifications</a>
          <h2 tabindex="-1" bind:this={heading}>{current.title || current.category_label}</h2>
          <p class="muted small">{current.category_label} · {dayOf(current.created_at)}, {time(current.created_at)}</p>
          {#if current.payload.tainted}<p><span class="tag warn">Written after reading outside content</span></p>{/if}
          <p class="pre">{current.text}</p>
          {#if current.conversation}<p><a href={`#/chat/${current.conversation}`}><Icon name="chat" size={16} />Open conversation</a></p>{/if}
        {:else}
          {#if chosen}<a class="back" href="#/notifications"><Icon name="back" size={16} />All notifications</a>{/if}
          <p class="empty">{chosen ? 'This notification is no longer there.' : 'Choose a notification to read it.'}</p>
        {/if}
      </article>
    </div>
  {/if}
</div>

<style>
  .list h2 { font-size: var(--fs-xs); color: var(--muted); margin: var(--sp-12) 0 var(--sp-4); }
  .list h2:first-child { margin-top: 0; }
  ul { list-style: none; margin: 0; padding: 0; }
  li a { display: flex; gap: var(--sp-8); padding: var(--sp-8); border-radius: var(--r-md); color: var(--text); text-decoration: none; }
  li a:hover { background: var(--hover); text-decoration: none; }
  li a[aria-current] { background: var(--select); }
  .mark-unread { flex: none; width: .5rem; height: .5rem; margin-top: var(--sp-4); border-radius: 50%; }
  .unread .mark-unread { background: var(--accent-line); }
  .unread .name { font-weight: 700; }
  .about { display: flex; flex-direction: column; min-width: 0; }
  .name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .detail h2 { overflow-wrap: anywhere; }
  .back { display: none; }
  @media (max-width: 860px) {
    .split > .panel.list { max-height: none; }
    .notifications:not(.detail-open) .detail, .detail-open .list, .row.detail-open { display: none; }
    .back { display: inline-flex; align-items: center; gap: var(--sp-6); min-height: 36px; margin-bottom: var(--sp-8); }
  }
</style>
