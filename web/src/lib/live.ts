// The live event stream: reminders, notifications, approvals, alerts (and their end) and server states as they come. It reconnects
// by itself; the server keeps this browser's cursor (moved once an event is
// shown), so nothing is missed while away.

import { api, stream } from './api';
import { conversations, live, session, toast } from './state.svelte';

const SHOWN: Record<string, string> = { reminder: 'bell', notification: 'bell', task: 'tasks', schedule: 'clock', alert: 'warn', update: 'download', ask: 'bell' };
let running = false;
// the newest event when this page first connected: what is not after it arrived while you were away
let before: number | null = null;

export async function loadUnread(): Promise<void> {
  try {
    live.unread = (await api.get('/v1/notifications/unread')).unread;
  } catch {
    /* the tab says why */
  }
}

export async function loadPending(): Promise<void> {
  try {
    live.approvals = (await api.get('/v1/approvals', { status: 'pending' })).approvals;
    live.alerts = (await api.get('/v1/admin/alerts')).active;
  } catch {
    /* shown on the pages that need them */
  }
}

export async function listen(): Promise<void> {
  if (running) return;
  running = true;
  await loadPending();
  let wait = 1000;
  while (session.signedIn) {
    try {
      for await (const event of stream('GET', '/v1/events/stream?ack=client')) {
        live.connected = true;
        wait = 1000;
        try {
          handle(event);
        } catch (error) {
          console.error(error); // a bug here must not bring the same event back for ever
        }
        // shown, so this browser's cursor may pass it; a lost acknowledgement only shows it again
        if (event.id) api.post('/v1/events/ack', { id: event.id }).catch(() => {});
      }
    } catch {
      /* the server went away: try again */
    }
    live.connected = false;
    await new Promise((resolve) => setTimeout(resolve, wait));
    wait = Math.min(wait * 2, 30_000);
  }
  running = false;
}

function handle(event: any): void {
  if (event.type === 'server') {
    live.server = event.state ?? event.payload?.state ?? 'running';
    // a stream that (re)connects says this first: what began while we were away was not announced to us
    live.started = { conversation: null };
    if (event.last !== undefined) before ??= event.last;
    loadUnread(); // one may have come or been read while the stream was down
    live.notifications++;
    return;
  }
  if (event.type === 'answer_started') {
    conversations.changed++;
    live.started = { conversation: event.conversation };
    return;
  }
  if (event.type === 'notifications_read' || event.category) {
    loadUnread();
    live.notifications++;
    if (event.type === 'notifications_read') return;
  }
  live.feed.unshift(event);
  live.feed.splice(50);
  if (event.type === 'approval' || event.type === 'approval_resolved') {
    const settled = event.payload?.approval;
    if (event.type === 'approval_resolved' && settled) {
      live.settled[settled.id] = settled;
      for (const id of Object.keys(live.settled).slice(0, -100)) delete live.settled[Number(id)];
    }
    loadPending();
    live.refresh++;
    return;
  }
  if (event.type === 'alert' || event.type === 'alert_resolved') loadPending(); // the badge counts the alerts that are still active
  const icon = SHOWN[event.type];
  // a notification you were away for waits in its tab: no toast
  if (icon && !(event.category && event.id <= (before ?? 0))) {
    // a scheduled run's question is long: the toast only says where to answer it (the run's conversation is in the list)
    const asking = event.type === 'ask' && event.payload?.stage === 'asked';
    const text = asking
      ? `${event.title} is waiting for your answer: open its conversation.`
      : `${event.title && event.type !== 'reminder' ? event.title + ': ' : ''}${event.text}`;
    toast(text, event.type === 'alert' ? 'error' : 'info', icon);
    if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
      new Notification(event.title || 'Clara', { body: asking ? text : event.text });
    }
  }
  live.refresh++;
}
