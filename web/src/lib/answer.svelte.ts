// The answer stream of the chat page: sending, following a run that goes on without us, drawing its events into the
// messages, stopping, and picking it up again. The page keeps what it draws and gives it here as `Page`: getters (and
// setters), so that a value is read when it is used and not copied.

import { ApiError, api, fileToBase64, stream, zone } from './api';
import { answerFolderCall, budgetBytes, isFolderTool } from './folders';
import { goalArgs, goalLine, goalRunStart, isGoalCommand } from './goal';
import { type Message, addCall, addText, blank, lineOf, openCall, yours } from './messages';
import { conversations, toast } from './state.svelte';
import { type Command, commandOf } from './skills';
import { isKeptQuestion } from './turns';
import { type WaitItem } from './waiting';

// A folder on this computer the browser reads for Clara's folder tools, for one conversation.
export type Folder = { id: string; name: string; handle: FileSystemDirectoryHandle; budgetMb: string; conversation: string | null };

export type Page = {
  readonly id: string | null; // the conversation on screen
  conversation: any;
  messages: Message[];
  draft: string;
  attached: File[];
  readonly loadError: string | null;
  readonly folder: Folder | null;
  readonly commands: Command[];
  readonly hasSubs: boolean;
  draw(found: any, history: any[], waiting: any[]): void;
  scrollDown(force?: boolean): void;
  startConversation(): Promise<string>;
  runGoal(args: string, typed: boolean): Promise<void>;
  loadGoal(id: string): Promise<unknown>;
  loadPanel(id: string): void;
  loadSubs(id: string): unknown;
  schedulePanel(id: string): void;
  scheduleSubs(id: string): void;
  goalEvent(event: any): void;
  planEvent(event: any): void;
  formMade(form: any): void;
};

// calls that can leave a file or a note for the side panel
const WRITES = new Set(['ws_write', 'ws_edit', 'ws_move', 'ws_delete', 'ws_run', 'vault_write', 'vault_edit', 'vault_move', 'vault_daily', 'vault_daily_block']);

export function answerStream(page: Page) {
  let busy = $state(false);
  let waiting = $state(false); // her answer waits (a sub agent's report, a request, her questions): a message you write now interrupts the wait
  let waitsFor = $state<WaitItem[]>([]); // the background work her answer waits for (the `waiting` event): the line above the box
  let pendingAsk = $state<any>(null); // ask_questions: the questions that replace the box you write in
  const unread = new Map<string, Message>(); // the messages written during a wait that she has not read yet, by the ref sent with them
  let outbox: string[] = []; // answers of a QCM to send Clara, one after the other, when she has finished the one before
  let turnFolder: Folder | null = null; // the folder the turn in progress was sent with: its tool calls read this one only
  let controller: AbortController | null = null;
  let stopped: AbortController | null = null; // the stream we ended with Stop: its end is not a lost connection
  let joins = 0; // the latest run asked to be followed wins
  let joining = false;
  let followed = ''; // the turn whose events we draw: what Stop stops

  /** Leaving a conversation: the answer in it goes on without us, only the stream we read it from is dropped. */
  function leave(): void {
    controller?.abort();
    controller = null;
    joins++;
    joining = false;
    busy = false;
    waiting = false;
    waitsFor = [];
    unread.clear();
    pendingAsk = null;
    outbox = [];
  }

  /** The stored messages of a conversation, drawn again (an answer that ended while we were not reading it). */
  async function refresh(id: string): Promise<void> {
    const [found, read] = await Promise.all([api.get(`/v1/conversations/${id}`), api.get(`/v1/conversations/${id}/messages`, { calls: true })]);
    if (page.id === id) page.draw(found, read.messages, found.approvals ?? []);
  }

  /** The conversation's goal, drawn again with the run that works on it followed (a goal that starts, resumes, or goes on after an approval). */
  async function followRun(id: string, said = ''): Promise<void> {
    const mine = ++joins;
    joining = true;
    try {
      const [found, read] = await Promise.all([api.get(`/v1/conversations/${id}`), api.get(`/v1/conversations/${id}/messages`, { calls: true })]);
      if (page.id !== id || mine !== joins) return;
      if (busy) {
        if (said) page.messages.push(lineOf(said)); // another follow got there first
        return;
      }
      page.draw(found, read.messages, []);
      void attach(id, found, read.messages, said);
    } finally {
      if (mine === joins) joining = false;
    }
  }

  /** The events stream says an answer began in a conversation (`null`: it has just reconnected, so any may have). */
  async function started(conversation: string | null): Promise<void> {
    const id = page.id;
    if (!id || busy || joining || page.conversation?.id !== id) return; // a conversation still loading reads `answering` itself
    if (conversation === null) {
      const found = await api.get(`/v1/conversations/${id}`).catch(() => null);
      if (!found?.answering || page.id !== id || busy || joining) return;
    } else if (conversation !== id) return;
    await followRun(id).catch(() => {});
  }

  /** The stream of an answer broke off (the connection, or the server): follow it again, or draw what was stored of it. */
  async function rejoin(id: string): Promise<void> {
    for (let wait = 1000; page.id === id && !busy; wait = Math.min(wait * 2, 30_000)) {
      await new Promise((resolve) => setTimeout(resolve, wait));
      if (page.id !== id || busy || joining) return;
      try {
        const found = await api.get(`/v1/conversations/${id}`);
        await (found.answering ? followRun(id) : refresh(id));
        return;
      } catch {
        /* the server is not back yet */
      }
    }
  }

  /** An answer of the QCM for Clara: sent now, or when she has finished the one before (the next question is already there to answer). */
  function tell(text: string): void {
    if (busy || outbox.length) outbox.push(text);
    else send(text);
  }

  function drain(): void {
    const next = outbox.shift();
    if (next !== undefined && !busy) send(next);
    else if (next !== undefined) outbox.unshift(next);
  }

  type Seen = { some: boolean; end: boolean }; // did the stream say anything, and did it say how the answer ended

  /** Draw the events of an answer into `current` until its stream ends (`id`: the conversation they belong to). */
  async function follow(events: AsyncIterable<any>, user: Message, current: Message, id: string, seen: Seen): Promise<void> {
    let turns = 0; // the turns of a goal this stream has begun: the first is the question already drawn, each after it is a divider and a reply of its own
    const bubbles = [current]; // her replies of this answer: a message written during a wait starts a new one, and the call that waits ends in the first
    try {
      for await (const event of events) {
        seen.some = true;
        if (event.type === 'done' || event.type === 'error') seen.end = true;
        else if (event.type === 'turn' || event.type === 'goal_turn') seen.end = false; // the next turn of a goal
        switch (event.type) {
          case 'goal_turn':
            page.goalEvent(event);
            if (turns++ > 0) {
              current.streaming = false;
              page.messages.push(Object.assign(blank('user'), { line: { text: `Goal, turn ${event.turn} of ${event.max_turns}` } }), blank('assistant'));
              user = page.messages[page.messages.length - 2];
              current = page.messages[page.messages.length - 1];
              current.question = user;
              current.streaming = true;
            }
            break;
          case 'goal_state':
            page.goalEvent(event);
            break;
          case 'plan':
            page.planEvent(event);
            break;
          case 'turn':
            followed = event.id ?? '';
            conversations.changed++; // the question is stored: the rail lists the conversation, or moves it up, at once
            break;
          case 'thinking':
            current.thinking = (current.thinking ?? '') + event.text;
            break;
          case 'token':
            addText(current, event.text);
            break;
          case 'tool_start':
            addCall(current, { name: event.name, arguments: event.arguments, running: true });
            if (event.name === 'delegate') page.scheduleSubs(id); // the sub agent is made as the call starts: its card shows as running
            break;
          case 'wait':
            waiting = !!event.on;
            break;
          case 'waiting':
            waitsFor = event.items ?? [];
            if (page.hasSubs) page.scheduleSubs(id); // a sub agent that ended leaves the list: its card says done, asked or failed
            break;
          case 'interjection': {
            // her answer to a message written during a wait: it comes after that message, as a message of its own
            const written = unread.get(event.ref);
            unread.delete(event.ref);
            let heard: Message;
            if (written) heard = written;
            else {
              page.messages.push(yours(event.message)); // written on another page, or before this one was opened
              heard = page.messages[page.messages.length - 1];
            }
            heard.heard = 'read';
            const at = page.messages.findIndex((item) => item.key === heard.key);
            const answer = blank('assistant');
            answer.streaming = true;
            page.messages.splice(at + 1, 0, answer);
            current.streaming = false;
            current = page.messages[at + 1];
            bubbles.push(current);
            break;
          }
          case 'tool': {
            const call = bubbles.map((bubble) => openCall(bubble, event.name, true)).find((found) => found);
            if (call) Object.assign(call, { running: false, result: event.result, granted: event.grant });
            else addCall(current, { name: event.name, arguments: event.arguments, result: event.result, granted: event.grant });
            if (WRITES.has(event.name)) page.schedulePanel(id);
            break;
          }
          case 'approval':
            // a request she asks again after answering a message: the one card is the new one
            for (const bubble of bubbles) {
              if (bubble.parts.some((part) => part.kind === 'approval' && part.approval.id === event.approval.id)) {
                bubble.parts = bubble.parts.filter((part) => !(part.kind === 'approval' && part.approval.id === event.approval.id));
              }
            }
            current.parts.push({ kind: 'approval', approval: event.approval });
            break;
          case 'qcm':
            current.parts.push({ kind: 'form', form: event.form });
            page.formMade(event.form);
            break;
          case 'questions':
            pendingAsk = event.ask;
            break;
          case 'questions_done':
            if (pendingAsk?.id === event.id) pendingAsk = null;
            break;
          case 'present':
            if (!current.presented.some((card) => (card.ref ?? card.path) === (event.ref ?? event.path))) current.presented.push(event);
            break;
          case 'retrying':
            current.notes.push(event.message);
            break;
          case 'warning':
            current.notes.push(event.message);
            current.compacting = false;
            break;
          case 'compacting':
            current.compacting = true;
            break;
          case 'compacted':
            current.compacting = false;
            current.notes.push(`Summarised: ${Math.round(event.before)}% → ${Math.round(event.after)}% of the context.`);
            break;
          case 'discarded':
            current.notes.push(`The replaced answer had run: ${event.tools.join(', ')} (what they changed stays changed).`);
            break;
          case 'done':
            user.id = event.message_id ?? undefined;
            user.versions = event.versions?.length > 1 ? event.versions : undefined;
            user.version = user.versions ? user.versions.indexOf(event.message_id) + 1 : undefined;
            if (page.conversation?.id === id) page.conversation.context = event.context;
            page.loadPanel(id);
            break;
          case 'error':
            current.error = event.message;
            break;
          case 'tool_requests':
            void answerFolderCalls(event, turnFolder);
            break;
        }
        page.scrollDown();
      }
    } finally {
      current.streaming = false;
    }
  }

  /** A turn that does not wait for its requests (unattended) sends no card with them: the ones still open go under the last answer. */
  function showCards(waiting: any[]): void {
    const last = page.messages.at(-1);
    if (last?.role !== 'assistant') return;
    const shown = new Set(page.messages.flatMap((message) => message.parts.flatMap((part) => (part.kind === 'approval' ? [part.approval.id] : []))));
    for (const approval of waiting) if (!shown.has(approval.id)) last.parts.push({ kind: 'approval', approval });
  }

  /** The end of a stream we were reading: ready for the next question, unless we left for another conversation. */
  async function finished(mine: AbortController, id: string | null, seen: Seen): Promise<void> {
    conversations.changed++;
    if (id) void page.loadGoal(id); // a goal ends or pauses with its stream: the line says how
    if (id && page.hasSubs) void page.loadSubs(id); // a stopped answer stops its sub agents
    if (controller !== mine) return; // left, or another stream has taken over
    controller = null;
    busy = false;
    waiting = false;
    for (const bubble of unread.values()) bubble.heard = undefined; // none was read: the server stored them, and the page reads them back
    unread.clear();
    pendingAsk = null; // the answer is over: nobody waits for these questions any more
    waitsFor = [];
    drain();
    if (!id) return;
    const latest = await api.get(`/v1/conversations/${id}`).catch(() => null);
    if (latest && page.id === id) {
      page.conversation = latest;
      if (!busy) showCards(latest.approvals ?? []);
    }
    if (!seen.end) {
      if (seen.some && stopped !== mine) void rejoin(id);
    } else if (latest?.answering && page.id === id && !busy) await followRun(id).catch(() => {}); // one waited behind this one
  }

  /** The browser answers a turn's folder calls from the folder that turn was sent with, and nothing else. */
  async function answerFolderCalls(event: any, granted: Folder | null): Promise<void> {
    const results: { id: string; content: string }[] = [];
    for (const call of event.calls ?? []) {
      const content = granted && isFolderTool(call.name)
        ? await answerFolderCall(granted.handle, call.name, call.arguments ?? {})
        : JSON.stringify({ error: 'The folder is no longer open in this conversation: open it again.' });
      results.push({ id: call.id, content });
    }
    await api.post(`/v1/turns/${event.turn}/tool-results`, { results }).catch((error) => toast((error as Error).message, 'error'));
  }

  async function send(text = page.draft, forkOf: number | null = null, carried?: { name: string; data: string }[]): Promise<void> {
    if (isGoalCommand(text) && forkOf === null && !carried) return page.runGoal(goalArgs(text), text === page.draft); // a goal command is never a message for the model
    if (page.conversation?.archived || page.loadError) return; // a conversation that did not load takes no message
    if (busy && waiting && forkOf === null && !carried) return interject(text);
    if (busy || (!text.trim() && !page.attached.length)) return;
    busy = true;
    const mine = new AbortController();
    controller = mine;
    const files = carried ?? await Promise.all(page.attached.map(async (file) => ({ name: file.name, data: await fileToBase64(file) })));
    let id = page.id;
    let current: Message | undefined;
    const seen: Seen = { some: false, end: false };
    const granted = page.folder;
    try {
      id ??= await page.startConversation();
      if (granted && !granted.conversation) granted.conversation = id;
      turnFolder = granted;
      if (forkOf !== null) {
        const index = page.messages.findIndex((message) => message.id === forkOf);
        if (index >= 0) page.messages = page.messages.slice(0, index);
      }
      const user = yours(text, commandOf(text, page.commands) ? text : undefined); // a command is drawn as one at once, as it is when the history is read back
      user.upload = files;
      user.attachments.push(...files.map((file) => ({ name: file.name })));
      const answer = blank('assistant');
      answer.streaming = true;
      page.messages.push(user, answer);
      current = page.messages[page.messages.length - 1];
      // the list's reactive copy, not `user`: what follow writes on it (the id, the versions) has to redraw
      const asked = page.messages[page.messages.length - 2];
      current.question = asked;
      page.draft = '';
      page.attached = [];
      page.scrollDown(true);
      // keep_running: the answer goes on if this page is closed or left, and is followed again from where it is
      const body = {
        message: text, conversation: id, attachments: files, timezone: zone, fork_of: forkOf ?? undefined, keep_running: true,
        folder: granted ? { id: granted.id, name: granted.name, budget_bytes: budgetBytes(granted.budgetMb) } : undefined,
      };
      await follow(stream('POST', '/v1/chat/stream', body, mine.signal), asked, current, id, seen);
      current.streaming = false;
      page.messages = [...page.messages];
    } catch (error) {
      if ((error as Error).name !== 'AbortError') toast((error as Error).message, 'error');
    } finally {
      if (current) current.streaming = false;
      turnFolder = null;
      finished(mine, id, seen);
    }
  }

  /** A message written while her answer waits: sent at once and drawn at once, and she reads it at the wait point (never in the middle of a sentence).
   *  Text only. The server refuses (409) when she is not waiting any more: the message goes back in the box. */
  async function interject(text: string): Promise<void> {
    const id = page.id;
    if (!id || !text.trim()) return;
    if (page.attached.length) {
      toast('A message written while Clara waits carries text only: send the files when she has answered.', 'info');
      return;
    }
    const ref = crypto.randomUUID();
    page.messages.push(Object.assign(yours(text), { heard: 'sent' as const }));
    const user = page.messages[page.messages.length - 1];
    unread.set(ref, user);
    page.draft = '';
    page.scrollDown(true);
    try {
      await api.post(`/v1/conversations/${id}/run/messages`, { message: text, ref });
    } catch (error) {
      unread.delete(ref);
      page.messages.splice(page.messages.findIndex((item) => item.key === user.key), 1);
      page.draft = text;
      toast(error instanceof ApiError && error.status === 409 ? 'Clara is not waiting any more: send your message when she has answered.' : (error as Error).message, error instanceof ApiError && error.status === 409 ? 'info' : 'error');
    }
  }

  /** Follow the answer Clara is still giving in a conversation we opened: the page was closed, or left, while she worked. */
  async function attach(id: string, found: any, history: any[], said = ''): Promise<void> {
    if (busy) return; // another follow of this answer got there first
    busy = true;
    const mine = new AbortController();
    controller = mine;
    let current: Message | undefined;
    const seen: Seen = { some: false, end: false };
    try {
      const events = stream('GET', `/v1/conversations/${id}/run`, undefined, mine.signal);
      const first = await events.next();
      if (first.done || first.value.type !== 'resume') return;
      // The question is already drawn when the stored history ends with it (the server keeps it from the send): once, not twice
      const resumed: string = first.value.message;
      if (first.value.hidden) {
        // a follow-up: its question is shown by no client; the answer goes after what is stored, and its ids go nowhere
        const answer = blank('assistant');
        answer.streaming = true;
        answer.question = [...page.messages].reverse().find((message) => message.role === 'user');
        page.messages.push(answer);
        current = page.messages[page.messages.length - 1];
        page.scrollDown(true);
        seen.some = true;
        await follow(events, blank('user'), current, id, seen);
        return;
      }
      let kept = page.messages.at(-1)?.role === 'user' && isKeptQuestion(history.at(-1), resumed);
      // A goal's run says all its turns again, from its first question: what the history holds before that question is drawn, the rest comes from the stream
      const began = goalRunStart(history, resumed);
      if (began >= 0 && began < history.length - 1) {
        page.draw(found, history.slice(0, began), []);
        kept = false;
      }
      let user = kept ? page.messages[page.messages.length - 1] : yours(resumed, goalLine(resumed) ?? undefined);
      for (const name of first.value.attachments ?? []) {
        if (!user.attachments.some((file) => file.name === name)) user.attachments.push({ name });
      }
      const answer = blank('assistant');
      answer.streaming = true;
      if (!kept) {
        page.messages.push(user);
        user = page.messages[page.messages.length - 1]; // the reactive copy, as in send
      }
      answer.question = user;
      if (said) page.messages.push(lineOf(said));
      page.messages.push(answer);
      current = page.messages[page.messages.length - 1];
      page.scrollDown(true);
      seen.some = true;
      await follow(events, user, current, id, seen);
      current.streaming = false;
      page.messages = [...page.messages];
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        // not an answer we can follow (it ended just now, or it is not kept running): what is stored is what there is
        await refresh(id).catch(() => {});
      } else if ((error as Error).name !== 'AbortError') toast((error as Error).message, 'error');
    } finally {
      if (current) current.streaming = false;
      finished(mine, id, seen);
    }
  }

  /** Stop the answer. It goes on without us, so it is told to stop; then what it had said is read back, marked as cut. */
  async function stop(): Promise<void> {
    const id = page.id;
    outbox = [];
    pendingAsk = null;
    waiting = false;
    stopped = controller;
    if (id) await api.del(`/v1/conversations/${id}/run${followed ? `?turn=${followed}` : ''}`).catch(() => {});
    controller?.abort();
    if (id) await refresh(id).catch(() => {});
    if (id) await page.loadGoal(id); // paused, « stopped by you »
  }

  return {
    get busy() { return busy; },
    get waiting() { return waiting; },
    get waitsFor() { return waitsFor; },
    get pendingAsk() { return pendingAsk; },
    /** The questions on screen are answered or dismissed. */
    asked: () => { pendingAsk = null; },
    /** Drop the stream we read, without telling the server: what was said is read back by the caller. */
    drop: () => { controller?.abort(); },
    leave, refresh, followRun, started, attach, send, stop, tell,
  };
}
