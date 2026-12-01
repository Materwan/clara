<script lang="ts">
  import { tick, untrack } from 'svelte';
  import ApprovalCard from '../components/ApprovalCard.svelte';
  import AskQuestions from '../components/AskQuestions.svelte';
  import Checkbox from '../components/Checkbox.svelte';
  import GoalLine from '../components/GoalLine.svelte';
  import GrantBar from '../components/GrantBar.svelte';
  import Icon from '../components/Icon.svelte';
  import ModeSelect from '../components/ModeSelect.svelte';
  import Mark from '../components/Mark.svelte';
  import MicButton from '../components/MicButton.svelte';
  import PlusMenu from '../components/PlusMenu.svelte';
  import PresentCard from '../components/PresentCard.svelte';
  import SidePanel from '../components/SidePanel.svelte';
  import SkillHint from '../components/SkillHint.svelte';
  import SkillMenu from '../components/SkillMenu.svelte';
  import { ApiError, type ReadOptions, api, fileToBase64, stream, zone } from '../lib/api';
  import { answerFolderCall, budgetBytes, isFolderTool } from '../lib/folders';
  import { type Document, repack, unpack } from '../lib/documents';
  import { type Answer, outcome, withText } from '../lib/dictation';
  import { type Goal, WAITING, afterEvent, goalArgs, goalLine, goalRunStart, isGoalCommand, startsGoal } from '../lib/goal';
  import { load as loadGrants } from '../lib/grants.svelte';
    import { markdown } from '../lib/markdown';
  import { type Plan, afterEvent as planAfter, afterRead } from '../lib/plan';
  import { type PanelFile, type PanelNote, type Presented, arrived, fold, panel, remember } from '../lib/panel.svelte';
  import { type Form, type Progress, newForm, quizMessage } from '../lib/qcm';
  import { type SubAgent } from '../lib/subagents';
  import { type Chip, type Command, chipsFor, commandOf, drawn, filterSkills, insertSkill, isCommand, menuKey, mirrorOf, optionId, resendOf, slashWord, typedCommand } from '../lib/skills';
  import { conversations, go, live, narrow, route, toast, ui } from '../lib/state.svelte';
  import { type Call, type Outcome, OUTCOME_TAGS, note, problems, type Settled, settle, summary, withoutWarnings } from '../lib/tools';
  import { isKeptQuestion, splitTurns } from '../lib/turns';
  import { type WaitItem, waitingLine } from '../lib/waiting';

  type Shown = Call & { open?: boolean };
  // Clara's reply in the order she made it: text, runs of tool calls (calls with no text between them), requests, forms
  type Part =
    | { kind: 'text'; text: string }
    | { kind: 'run'; calls: Shown[]; open: boolean }
    | { kind: 'approval'; approval: any }
    | { kind: 'form'; form: any };
  type Message = {
    key: number; // what the list is keyed by: a message keeps it while older ones are added above it
    id?: number;
    role: 'user' | 'assistant';
    content: string; // the message as it is stored: what you wrote, and the documents in it (a reply's text is in its parts)
    shown?: string; // your words alone: what the bubble draws (the documents are chips)
    command?: boolean; // a skill command the server expanded: `content` is the instructions it became, `shown` what you typed (sent again as typed)
    quiz?: { label: string; body: string }; // an answer sent from the QCM panel: drawn as a label and what was answered
    documents?: Document[]; // the documents of a stored message, kept to put them back when you edit it
    attachments: { name: string; chars?: number }[];
    parts: Part[];
    thinking?: string;
    thinkingOpen?: boolean;
    presented: Presented[]; // files Clara handed over: cards at the end of the answer
    notes: string[];
    versions?: number[];
    version?: number;
    line?: { text: string; note?: boolean }; // a thin divider instead of a bubble: a stored goal message (« Goal, turn 3 of 10 »), or a note from /goal that is not stored
    question?: Message; // a reply: the question it answers (the message before it), so that no reply reads its place in the list
    heard?: 'sent' | 'read'; // a message written while Clara waited: sent (she has not read it yet) or read at the wait point
    streaming?: boolean;
    compacting?: boolean; // the answer is complete and stored; the conversation is being summarised after it
    error?: string;
    interrupted?: boolean; // the stored reply was cut off (its text says why)
    upload?: { name: string; data: string }[]; // the files of a question not stored yet, to send again with it
  };

  let keys = 0;
  const blank = (role: Message['role'], content = ''): Message => ({ key: ++keys, role, content, attachments: [], parts: [], presented: [], notes: [] });
  /** Your message as the site draws it: your words in the bubble, a chip for each document in it. `said`: what the server says you typed, for a skill command. */
  function yours(content: string, said?: string): Message {
    const command = isCommand(said);
    const sent = command ? typedCommand(said, content) : unpack(content);
    const message = blank('user', content);
    message.command = command;
    const goalRow = goalLine(said);
    if (goalRow) message.line = { text: goalRow }; // a turn of a goal: not something you wrote
    message.quiz = quizMessage(content) ?? undefined;
    message.shown = sent.text;
    message.documents = sent.documents;
    message.attachments = sent.documents.map(({ name, chars }) => ({ name, chars }));
    return message;
  }
  const SILENT = new Set(['qcm']); // the form is its own card
  // calls that can leave a file or a note for the side panel
  const WRITES = new Set(['ws_write', 'ws_edit', 'ws_move', 'ws_delete', 'ws_run', 'vault_write', 'vault_edit', 'vault_move', 'vault_daily', 'vault_daily_block']);
  const INTERRUPTED = '[This answer was interrupted'; // the note the server stores at the end of a reply cut off (turn.py)

  let conversationId = $derived(route.params.id ?? null);
  let conversation = $state<any>(null);
  let messages = $state<Message[]>([]);
  let loadError = $state<string | null>(null); // why the conversation on screen could not be read (null: it was, or is being)
  let draft = $state('');
  let attached = $state<File[]>([]);
  // A folder on this computer (DECISIONS.md, « Folders on your computer »): the browser reads it for Clara's folder tools.
  // It belongs to the conversation it was opened in (or to the first message sent from it); leaving that ends it.
  type Folder = { id: string; name: string; handle: FileSystemDirectoryHandle; budgetMb: string; conversation: string | null };
  let folder = $state<Folder | null>(null);
  let turnFolder: Folder | null = null; // the folder the turn in progress was sent with: its tool calls read this one only
  const folderSupported = typeof window !== 'undefined' && 'showDirectoryPicker' in window;
  // The side panel: what Clara made in this conversation (files, vault notes, QCMs), and the questions she waits on
  let side = $state<{ files: PanelFile[]; notes: PanelNote[]; forms: Form[] }>({ files: [], notes: [], forms: [] });
  let sideOpen = $state(false);
  let subs = $state<SubAgent[]>([]); // the sub agents this conversation started: cards in the side panel
  let subsSeq = 0; // the latest read of them: an older one that ends late is dropped
  let subsTimer: ReturnType<typeof setTimeout> | undefined;
  let quiz = $state<string | null>(null); // the QCM open in the panel (null: the list of cards)
  let pendingAsk = $state<any>(null); // ask_questions: the questions that replace the box you write in
  let outbox: string[] = []; // answers of a QCM to send Clara, one after the other, when she has finished the one before
  let panelTimer: ReturnType<typeof setTimeout> | undefined;
  let busy = $state(false);
  let waiting = $state(false); // her answer waits (a sub agent's report, a request, her questions): a message you write now interrupts the wait
  let waitsFor = $state<WaitItem[]>([]); // the background work her answer waits for (the `waiting` event): the line above the box
  const unread = new Map<string, Message>(); // the messages written during a wait that she has not read yet, by the ref sent with them
  let goal = $state<Goal | null>(null); // the conversation's goal (`/goal`): the line above the box
  let goalPending = $state(false); // a /goal command is on its way
  let plan = $state<Plan | null>(null); // Clara's plan for the conversation: a card in the side panel, read only
  let planSeq = 0; // bumped by every `plan` event: a read that began before one is older than it and is dropped
  let goalSeq = 0; // bumped by every event that says what the goal is: a read that began before it is older than it and is dropped
  const compacting = $derived(messages.some((message) => message.compacting));
  let dragging = $state(false);
  let controller: AbortController | null = null;
  let models = $state<any>({ models: [], default: '' });
  let fresh = $state({ incognito: false, local_only: false, model: '', packs: ['web'] as string[], mode: null as string | null });
  /** The mode of the conversation on screen: its own (null: it follows), the one it runs in, and where that comes from. */
  let mode = $state<{ own: string | null; mode: string; source: string }>({ own: null, mode: 'default', source: 'default' });
  let projectMode = $state<string | null>(null);
  /** The special tools you can switch on in a chat (the "+" menu), and the projects to choose from. */
  let packList = $state<any[]>([]);
  let projectList = $state<any[]>([]);
  /** A project chosen in the menu for a conversation not started yet (undefined: the one it was started from). */
  let chosenProject = $state<number | null | undefined>(undefined);
  /** The project a conversation belongs to: its own, or for a new one the project it was started from (#/chat?project=). */
  let projectId = $derived(conversationId ? (conversation?.project ?? null)
    : (chosenProject !== undefined ? chosenProject : Number(route.query.get('project')) || null));
  let activePacks = $derived<string[]>(conversationId ? (conversation?.packs ?? ['web']) : fresh.packs);
  let projectName = $state('');
  let editing = $state<number | null>(null);
  let editText = $state('');
  let skipReload = '';
  let scroller: HTMLElement | undefined = $state();
  let picker: HTMLInputElement | undefined = $state();

  $effect(() => {
    const id = conversationId;
    if (id && id === skipReload) {
      skipReload = ''; // only the reload that `send` made unnecessary: coming back later reads the conversation
      return;
    }
    load(id);
  });

  // Leaving the conversation a folder was opened in ends the folder (a folder opened in a new chat waits for its first message)
  $effect(() => {
    const id = conversationId;
    untrack(() => {
      if (folder?.conversation && folder.conversation !== id) folder = null;
    });
  });

  // The project of the conversation: its name for the header, and for a conversation not started yet the special tools the project begins
  // its conversations with (the "+" menu can still change them); outside any project a new conversation has web search only.
  $effect(() => {
    const id = projectId;
    projectName = '';
    projectMode = null;
    const fresher = untrack(() => !conversationId);
    if (!id) {
      if (fresher) fresh.packs = ['web'];
      return;
    }
    api.get(`/v1/projects/${id}`).then((project) => {
      if (projectId !== id) return;
      projectName = project.name;
      projectMode = project.mode;
      if (!conversationId) fresh.packs = project.packs;
    }).catch(() => {});
  });

  // The mode of the conversation on screen. A conversation not started yet has the one you pick for it, else its project's, else the default.
  $effect(() => {
    const id = conversationId;
    void live.refresh;
    if (!id) {
      mode = fresh.mode !== null ? { own: fresh.mode, mode: fresh.mode, source: 'own' }
        : projectMode !== null ? { own: null, mode: projectMode, source: 'project' } : { own: null, mode: 'default', source: 'default' };
      return;
    }
    api.get(`/v1/conversations/${id}/mode`).then((found) => {
      if (conversationId === id) mode = found;
    }).catch(() => {});
  });
  const followed = $derived(mode.source === 'project' ? 'the project' : mode.source === 'automation' ? 'its automation' : 'the default');

  async function setMode(value: string | null): Promise<void> {
    if (loadError) return;
    if (!conversationId) {
      fresh.mode = value;
      return;
    }
    try {
      mode = await api.put(`/v1/conversations/${conversationId}/mode`, { mode: value });
      conversation = await api.get(`/v1/conversations/${conversationId}`); // a sub agent's conversation has the mode's packs on now (a chat: none, Clara may load them)
    } catch (error) {
      toast((error as Error).message, 'error');
    }
  }

  // The conversation read outside content (a page, a mail, a file from outside): `conversation.tainted`, read again at the end of each answer.
  // The tag is a button because a title does not show on a touch screen: it opens the same sentence under the header.
  let taintOpen = $state(false);
  const taintNote = $derived(
    (conversation?.dictation
      ? 'A dictation went into this conversation, and a microphone also hears other voices, so it counts as outside content for good. '
      : 'This conversation read outside content (a page, a mail, a file from outside). ') +
    'Its mode gives each tool the verdict « if tainted »: a tool the mode lets run may still ask or be refused.',
  );
  // how the requests of this conversation's calls ended: as it was opened, then as the event stream tells (docs/DECISIONS.md)
  const settled = $derived<Settled>({ ...(conversation?.settled ?? {}), ...live.settled });
  const tagOf = (bad: Outcome): string => (bad === 'asked' ? 'tag warn' : 'tag danger');

  let loads = 0; // the latest load: an older one that ends late draws nothing

  /** Leaving a conversation: the answer in it goes on without us, only the stream we read it from is dropped. */
  function leave(): void {
    controller?.abort();
    controller = null;
    busy = false;
    waiting = false;
    waitsFor = [];
    unread.clear();
  }

  // Opening a conversation: the answer must start within 15 s on a slow link, or it is asked again; a long history is read to its end.
  const OPEN: ReadOptions = { timeout: 15_000, retries: 2 };

  /** The lists the pickers offer (models, tool packs, projects). Small, and not needed to read a conversation: they load beside it. */
  async function loadPickers(): Promise<void> {
    const [found, packs, projects] = await Promise.all([
      api.get('/v1/models').catch(() => null),
      api.get('/v1/packs', { where: 'chat' }).catch(() => null),
      api.get('/v1/projects').catch(() => null),
    ]);
    if (found) models = found;
    if (packs) packList = packs.packs;
    if (projects) projectList = projects.projects;
  }

  async function load(id: string | null): Promise<void> {
    const mine = ++loads;
    leave();
    conversation = null;
    goal = null;
    goalSeq++;
    plan = null;
    planSeq++;
    taintOpen = false;
    drawing++; // the older exchanges of the conversation before are not drawn into this one
    messages = [];
    loadError = null;
    side = { files: [], notes: [], forms: [] };
    subs = [];
    subsSeq++;
    sideOpen = false;
    quiz = null;
    pendingAsk = null;
    waiting = false;
    unread.clear();
    outbox = [];
    clearTimeout(panelTimer);
    clearTimeout(subsTimer);
    void loadPickers();
    if (!id) {
      chosenProject = undefined;
      return;
    }
    // The conversation and its messages do not depend on each other: asked together, not one after the other
    const asked = api.get(`/v1/conversations/${id}`, undefined, OPEN);
    const told = api.get(`/v1/conversations/${id}/messages`, { calls: true }, OPEN);
    told.catch(() => {}); // read below; if the first answer fails, this one's failure is not left unhandled
    try {
      const found = await asked;
      if (mine !== loads) return;
      conversation = found;
      const history = (await told).messages;
      if (mine !== loads) return;
      // An answer still being given is followed from its start: its approval cards come with it
      draw(found, history, found.answering ? [] : (found.approvals ?? []));
      loadPanel(id, true);
      void loadGoal(id);
      void loadPlan(id, true);
      void loadSubs(id, true);
      if (found.answering) attach(id, found, history);
    } catch (error) {
      if (mine !== loads) return;
      if (error instanceof ApiError && error.status === 404) {
        // It is gone (deleted from another client): nothing to try again
        toast(error.message, 'error');
        go('/chat');
      } else {
        // The link failed, or the server did not answer: stay here, say so, and let you try again
        conversation = null;
        loadError = (error as Error).message;
      }
    }
  }

  // A long conversation is drawn newest first, a few exchanges at a time, each step in its own task: the newest exchange
  // shows at once, and the page stays responsive while the older ones are added above it.
  const DRAW_STEP = 5; // exchanges per step
  let drawing = 0; // the draw in progress: a newer draw, or leaving the page or the conversation, cancels its steps

  function draw(found: any, history: any[], waiting: any[]): void {
    conversation = found;
    const mine = ++drawing;
    const turns = splitTurns(history);
    let end = turns.length;
    const step = (first: boolean): void => {
      if (mine !== drawing) return;
      const start = Math.max(0, end - DRAW_STEP);
      const chunk = group(turns.slice(start, end).flat(), first ? waiting : []);
      end = start;
      if (first) {
        messages = chunk;
        scrollDown(true);
      } else {
        messages = [...chunk, ...messages]; // one assignment: a shift of the reactive list would be a write per message
        // the older messages go above the screen: it moves down by as much, unless it is pinned to the bottom
        if (following) void scrollDown();
        else if (scroller) scroller.scrollTop += chunk.length * (ESTIMATE + gap);
      }
      if (end > 0) setTimeout(() => step(false), 0);
    };
    step(true);
  }

  $effect(() => () => {
    drawing++; // leaving the page: the older exchanges still to be drawn are left out
    observer?.disconnect();
  });

  /** The stored messages of a conversation, drawn again (an answer that ended while we were not reading it). */
  async function refresh(id: string): Promise<void> {
    const [found, read] = await Promise.all([api.get(`/v1/conversations/${id}`), api.get(`/v1/conversations/${id}/messages`, { calls: true })]);
    if (conversationId === id) draw(found, read.messages, found.approvals ?? []);
  }

  // ---- /goal (lib/goal.ts, DECISIONS.md « /goal ») -----------------------------------------------------------------
  /** Read the goal of a conversation. An answer that began before an event of the followed stream is older than it and is dropped, unless nothing is known yet. */
  async function loadGoal(id: string): Promise<{ goal: Goal | null; running: boolean } | null> {
    const seq = goalSeq;
    try {
      const found = await api.get(`/v1/conversations/${id}/goal`);
      if (conversationId === id && (seq === goalSeq || !goal)) goal = found.goal;
      return found;
    } catch {
      return null; // the line is a convenience: the conversation does not depend on it
    }
  }

  /** A line in the conversation that is not a message: what a /goal command answered. Not stored, so a reload leaves it out. */
  const lineOf = (text: string): Message => Object.assign(blank('user'), { line: { text, note: true } });

  function say(text: string): void {
    messages.push(lineOf(text));
    void scrollDown(true);
  }

  /** The conversation's goal, drawn again with the run that works on it followed (a goal that starts, resumes, or goes on after an approval). */
  async function followRun(id: string, said = ''): Promise<void> {
    const [found, read] = await Promise.all([api.get(`/v1/conversations/${id}`), api.get(`/v1/conversations/${id}/messages`, { calls: true })]);
    if (conversationId !== id) return;
    draw(found, read.messages, []);
    void attach(id, found, read.messages, said);
  }

  /** What follows `/goal`, sent to the goal route and never to the model. `typed`: it came from the box, which is emptied once the server took it. */
  async function runGoal(args: string, typed = false): Promise<void> {
    if (goalPending || conversation?.archived || loadError) return;
    goalPending = true;
    const wasBusy = busy;
    try {
      let id = conversationId;
      if (!id && !startsGoal(args)) {
        // nothing to show, clear or resume in a conversation that does not exist yet: no empty conversation made for it
        if (typed) draft = '';
        say('No goal in this conversation: write /goal <condition>.');
        return;
      }
      id ??= await startConversation();
      const reply = await api.post(`/v1/conversations/${id}/goal`, { text: args, timezone: zone });
      if (typed) draft = '';
      goal = reply.goal;
      goalSeq++;
      if (reply.running && !busy) await followRun(id, reply.message);
      else {
        if (wasBusy && !reply.running) {
          controller?.abort(); // the goal was cleared under a stream we were reading: what it had said is read back
          await refresh(id).catch(() => {});
        }
        say(reply.message);
      }
    } catch (error) {
      toast((error as Error).message, 'error');
    } finally {
      goalPending = false;
    }
  }

  // The goal goes on by itself after you answer the approval it waited for: the answer changes `live.refresh`, and the run that continues it is followed
  $effect(() => {
    void live.refresh;
    const id = conversationId;
    if (!id) return;
    untrack(async () => {
      if (goal?.state !== 'paused' || goal.reason !== WAITING || busy) return;
      const found = await loadGoal(id);
      if (found?.running && !busy && conversationId === id) await followRun(id);
    });
  });

  // ---- dictation (lib/dictation.ts, components/MicButton.svelte) ------------------------------------------------------
  /** What the server made of a dictation: nothing was heard; the text was sent (a run to follow, as for a goal); or it waits in the box for you to read and send.
   *  A page with no conversation yet opens the one the server used or made for the web client. Whatever the answer, that conversation is tainted for good. */
  async function dictated(answer: Answer): Promise<void> {
    const kind = outcome(answer);
    if (kind === 'silence') {
      toast('Nothing was heard: nothing was sent.');
      return;
    }
    const id = answer.conversation;
    if (!id) return;
    conversations.changed++;
    if (kind === 'compose') {
      draft = withText(draft, answer.text);
      toast('The dictation is in the box: read it, then send.');
    }
    if (conversationId !== id) go('/chat/' + id); // the page loads it, and follows its run when the server started one
    else if (kind === 'follow') await followRun(id);
    else conversation = await api.get(`/v1/conversations/${id}`).catch(() => conversation); // tainted now: the header says so
    if (kind === 'compose') {
      await tick();
      box?.focus();
      box?.setSelectionRange(draft.length, draft.length);
    }
  }

  // ---- the side panel -------------------------------------------------------------------------------------
  const cards = $derived(side.files.length + side.notes.length + side.forms.length + subs.length + (plan ? 1 : 0));
  const showPanel = $derived(cards > 0 && sideOpen);

  /** Read what the side panel shows. `first`: the conversation has just been opened (the panel starts closed, unless you left it open). */
  async function loadPanel(id: string, first = false): Promise<void> {
    try {
      const found = await api.get(`/v1/conversations/${id}/panel`);
      if (conversationId !== id) return;
      const before = cards;
      // a QCM Clara has just made is not stored until her message ends: it stays in the list until the server has it
      const unsaved = side.forms.filter((form) => form.pending && !found.forms.some((item: Form) => item.ref === form.ref));
      const next = { files: found.files, notes: found.notes ?? [], forms: [...found.forms, ...unsaved] };
      // a card that reaches a folded Made here opens it again
      if (!first && (arrived(side.files, next.files, (file) => file.path) || arrived(side.notes, next.notes, (note) => note.path) || arrived(side.forms, next.forms, (form) => form.ref))) fold('made', false);
      side = next;
      if (first) sideOpen = panel.choice === 'open' && cards > 0;
      else if (cards > before && panel.choice !== 'closed') sideOpen = true;
    } catch {
      /* the panel is a convenience: the conversation does not depend on it */
    }
  }

  /** Read the plan (`null`: there is none yet) and show it. `first`: the conversation has just been opened, so the panel opens only if you left it open. */
  async function loadPlan(id: string, first = false): Promise<void> {
    const started = planSeq;
    try {
      const found: Plan | null = await api.get(`/v1/conversations/${id}/plan`);
      if (conversationId === id) showPlan(afterRead(plan, found, started, planSeq), first);
    } catch {
      /* the plan is a convenience: the conversation does not depend on it */
    }
  }

  /** The plan on screen changes: the panel opens by itself when it is the first card, unless you closed it (as for a file). */
  function showPlan(next: Plan | null, first = false): void {
    const before = cards;
    plan = next;
    if (first) sideOpen = sideOpen || (panel.choice === 'open' && cards > 0);
    else if (cards > before && panel.choice !== 'closed') sideOpen = true;
  }

  /** Read the sub agents of the conversation (the server says each one's state). The panel opens by itself on the first card, as for a file. */
  async function loadSubs(id: string, first = false): Promise<void> {
    const mine = ++subsSeq;
    try {
      const found: SubAgent[] = (await api.get(`/v1/conversations/${id}/sub-agents`)).sub_agents;
      if (conversationId !== id || mine !== subsSeq) return;
      const before = cards;
      if (!first && arrived(subs, found, (sub) => sub.id)) fold('subs', false); // a new sub agent opens a folded section again
      subs = found;
      if (first) sideOpen = sideOpen || (panel.choice === 'open' && cards > 0);
      else if (cards > before && panel.choice !== 'closed') sideOpen = true;
    } catch {
      /* the cards are a convenience: the conversation does not depend on them */
    }
  }

  function scheduleSubs(id: string): void {
    clearTimeout(subsTimer);
    subsTimer = setTimeout(() => loadSubs(id), 400);
  }

  function schedulePanel(id: string): void {
    clearTimeout(panelTimer);
    panelTimer = setTimeout(() => loadPanel(id), 400);
  }

  function togglePanel(): void {
    sideOpen = !sideOpen;
    remember(sideOpen ? 'open' : 'closed');
  }

  function closePanel(): void {
    sideOpen = false;
    remember('closed');
  }

  // A panel open beside the chat would turn into a drawer over it when the window narrows: it closes then (the choice
  // you made with the panel button is not changed).
  $effect(() => {
    if (narrow.rail) sideOpen = false;
  });

  function openQuiz(ref: string): void {
    quiz = ref;
    sideOpen = true;
  }

  function progressed(ref: string, progress: Progress): void {
    side.forms = side.forms.map((form) => (form.ref === ref ? { ...form, progress } : form));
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

  function addText(message: Message, text: string): void {
    const last = message.parts.at(-1);
    if (last?.kind === 'text') last.text += text;
    else message.parts.push({ kind: 'text', text });
  }

  function addCall(message: Message, call: Shown): void {
    if (SILENT.has(call.name)) return;
    const last = message.parts.at(-1);
    if (last?.kind === 'run') last.calls.push(call);
    else message.parts.push({ kind: 'run', calls: [call], open: false });
  }

  /** The first call of that name still waiting for its result (several calls of a round may run at once). */
  function openCall(message: Message, name: string, running: boolean): Shown | undefined {
    for (const part of message.parts) {
      if (part.kind !== 'run') continue;
      const call = part.calls.find((item) => item.name === name && (running ? item.running : item.result === undefined));
      if (call) return call;
    }
    return undefined;
  }

  function group(history: any[], waiting: any[]): Message[] {
    const shown: Message[] = [];
    let answer: Message | null = null;
    for (const item of history) {
      if (item.role === 'user') {
        const message = yours(item.content, item.shown);
        Object.assign(message, { id: item.id, versions: item.versions, version: item.version });
        shown.push(message);
        answer = null;
        continue;
      }
      if (!answer) {
        answer = blank('assistant');
        answer.question = shown.at(-1);
        shown.push(answer);
      }
      if (item.role === 'assistant') {
        if (item.content?.includes(INTERRUPTED)) answer.interrupted = true;
        if (item.thinking) answer.thinking = (answer.thinking ? `${answer.thinking}\n\n` : '') + item.thinking;
        if (item.content) addText(answer, (answer.parts.at(-1)?.kind === 'text' ? '\n\n' : '') + item.content);
        for (const call of item.tool_calls ?? []) addCall(answer, { name: call.name, arguments: call.arguments });
        for (const form of item.forms ?? []) answer.parts.push({ kind: 'form', form });
        for (const card of item.presented ?? []) if (!answer.presented.some((shown) => (shown.ref ?? shown.path) === (card.ref ?? card.path))) answer.presented.push(card);
      } else if (item.role === 'tool') {
        const open = openCall(answer, item.tool_name, false);
        if (open) open.result = item.content;
      }
    }
    if (answer) for (const approval of waiting) answer.parts.push({ kind: 'approval', approval });
    return shown;
  }

  // The page follows the answer as it streams, until you scroll up to read: then it stays where you are, and follows again once you are back at the bottom.
  let following = true;
  let lastTop = 0;

  // ---- the list, a window at a time -----------------------------------------------------------------------------------
  // Only the messages on the screen and just around it are drawn. The others are spacers: each stands for the height the
  // message had when it was last drawn, or an estimate if it never was. A drawn message reports its height (measure and
  // onResize), so the spacers stay right, and what is on the screen stays where it was when a message above it changes size.
  const ESTIMATE = 120; // px: a message that has not been drawn yet
  const heights = new Map<number, number>(); // message key -> its height when it was drawn
  let tops: number[] = []; // where each message starts, from the top of the list, the gap after each included
  let keyIndex = new Map<number, number>(); // message key -> its place in the list
  let gap = 0; // the space between two messages
  let dirty = true; // tops must be worked out again
  let windowEl = $state<HTMLElement>();
  let range = $state({ start: 0, end: 0, padTop: 0, padBottom: 0 }); // the messages drawn now, and the spacers around them
  const shown = $derived(messages.slice(range.start, range.end));

  /** The first of the first n entries that is above y (binary search: the entries are in order). */
  function upperBound(values: number[], y: number, n: number): number {
    let low = 0;
    let high = n;
    while (low < high) {
      const mid = (low + high) >> 1;
      if (values[mid] <= y) low = mid + 1;
      else high = mid;
    }
    return low;
  }

  function rebuild(): void {
    const n = messages.length;
    if (windowEl) gap = parseFloat(getComputedStyle(windowEl).rowGap) || 0;
    tops = new Array<number>(n + 1);
    keyIndex = new Map();
    tops[0] = 0;
    for (let i = 0; i < n; i++) {
      const key = messages[i].key;
      keyIndex.set(key, i);
      tops[i + 1] = tops[i] + (heights.get(key) ?? ESTIMATE) + gap;
    }
    dirty = false;
  }

  /** Works out which messages the screen needs now, and the spacers for the rest. */
  function reflow(): void {
    if (!scroller || !windowEl) return;
    const n = messages.length;
    if (dirty) rebuild();
    // how far the top of the screen is below the top of the list (the scroll position, less the padding above the list)
    const relTop = scroller.getBoundingClientRect().top - windowEl.getBoundingClientRect().top;
    const view = scroller.clientHeight;
    const margin = Math.max(view, 600);
    const start = Math.max(0, upperBound(tops, relTop - margin, n) - 1);
    let end = Math.min(n, upperBound(tops, relTop + view + margin, n));
    if (end <= start) end = Math.min(n, start + 1);
    const next = { start, end, padTop: tops[start] ?? 0, padBottom: tops[n] - tops[end] };
    if (next.start !== range.start || next.end !== range.end || next.padTop !== range.padTop || next.padBottom !== range.padBottom) {
      range = next;
    }
  }

  /** At the bottom: the page moves to the newest message, and the messages drawn follow it there. */
  function pin(): void {
    if (!scroller) return;
    scroller.scrollTop = scroller.scrollHeight;
    reflow();
  }

  /** Drawn messages report their heights here, once per batch (before the browser paints). */
  function onResize(entries: ResizeObserverEntry[]): void {
    if (!scroller || !windowEl) return;
    if (dirty) rebuild();
    const changed: { key: number; index: number; was: number; now: number }[] = [];
    for (const entry of entries) {
      const key = Number((entry.target as HTMLElement).dataset.key);
      const index = keyIndex.get(key);
      const now = entry.borderBoxSize?.[0]?.blockSize ?? entry.contentRect.height;
      const was = heights.get(key) ?? ESTIMATE;
      if (index !== undefined && Math.abs(now - was) >= 0.5) changed.push({ key, index, was, now });
    }
    if (!changed.length) return;
    if (!following) {
      // what is above the screen grew or shrank: the scroll moves by as much, so what is on the screen stays where it is
      const relTop = scroller.getBoundingClientRect().top - windowEl.getBoundingClientRect().top;
      let shift = 0;
      for (const c of changed) if (tops[c.index] < relTop) shift += c.now - c.was;
      scroller.scrollTop += shift;
    }
    for (const c of changed) heights.set(c.key, c.now);
    dirty = true;
    reflow();
    if (following) void scrollDown();
  }

  const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(onResize);

  /** A drawn message: its element reports its height (see onResize). */
  function measure(node: HTMLElement, key: number) {
    node.dataset.key = String(key);
    observer?.observe(node);
    return {
      destroy: () => observer?.unobserve(node),
    };
  }

  // The list changed (messages added, replaced or removed): its layout is worked out again
  $effect(() => {
    void messages.length;
    untrack(() => {
      dirty = true;
      reflow();
    });
  });

  // The screen changed size: the messages it needs change too
  $effect(() => {
    if (!scroller) return;
    const watch = new ResizeObserver(() => untrack(reflow));
    watch.observe(scroller);
    return () => watch.disconnect();
  });

  function onScroll(): void {
    if (!scroller) return;
    const away = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight;
    if (away <= 2) following = true;
    else if (scroller.scrollTop < lastTop) following = false;
    else if (away < 40) following = true;
    lastTop = scroller.scrollTop;
    reflow();
  }

  /** Keeps the newest message in view while the page is at the bottom. `force`: go to the bottom now. */
  async function scrollDown(force = false): Promise<void> {
    if (force) following = true;
    if (!following) return;
    await tick(); // the list draws what was added first
    if (following) pin();
  }

  /** Archived: no new message. Unarchiving here is the same switch as the rail's. */
  async function unarchive(): Promise<void> {
    try {
      await api.patch(`/v1/conversations/${conversation.id}`, { archived: false });
      conversation = { ...conversation, archived: false, archived_by: '' };
    } catch (error) {
      toast((error as Error).message, 'error');
    }
  }

  /** Draw the events of an answer into `current` until its stream ends (`id`: the conversation they belong to). */
  async function follow(events: AsyncIterable<any>, user: Message, current: Message, id: string): Promise<void> {
    let turns = 0; // the turns of a goal this stream has begun: the first is the question already drawn, each after it is a divider and a reply of its own
    const bubbles = [current]; // her replies of this answer: a message written during a wait starts a new one, and the call that waits ends in the first
    try {
      for await (const event of events) {
        switch (event.type) {
          case 'goal_turn':
            goal = afterEvent(goal, event);
            goalSeq++;
            if (turns++ > 0) {
              current.streaming = false;
              messages.push(Object.assign(blank('user'), { line: { text: `Goal, turn ${event.turn} of ${event.max_turns}` } }), blank('assistant'));
              user = messages[messages.length - 2];
              current = messages[messages.length - 1];
              current.question = user;
              current.streaming = true;
            }
            break;
          case 'goal_state':
            goal = afterEvent(goal, event);
            goalSeq++;
            break;
          case 'plan':
            planSeq++;
            showPlan(planAfter(plan, event));
            break;
          case 'turn':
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
            if (event.name === 'delegate') scheduleSubs(id); // the sub agent is made as the call starts: its card shows as running
            break;
          case 'wait':
            waiting = !!event.on;
            break;
          case 'waiting':
            waitsFor = event.items ?? [];
            if (subs.length) scheduleSubs(id); // a sub agent that ended leaves the list: its card says done, asked or failed
            break;
          case 'interjection': {
            // her answer to a message written during a wait: it comes after that message, as a message of its own
            const written = unread.get(event.ref);
            unread.delete(event.ref);
            let heard: Message;
            if (written) heard = written;
            else {
              messages.push(yours(event.message)); // written on another page, or before this one was opened
              heard = messages[messages.length - 1];
            }
            heard.heard = 'read';
            const at = messages.findIndex((item) => item.key === heard.key);
            const answer = blank('assistant');
            answer.streaming = true;
            messages.splice(at + 1, 0, answer);
            current.streaming = false;
            current = messages[at + 1];
            bubbles.push(current);
            break;
          }
          case 'tool': {
            const call = bubbles.map((bubble) => openCall(bubble, event.name, true)).find((found) => found);
            if (call) Object.assign(call, { running: false, result: event.result, granted: event.grant });
            else addCall(current, { name: event.name, arguments: event.arguments, result: event.result, granted: event.grant });
            if (WRITES.has(event.name)) schedulePanel(id);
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
            if (!side.forms.some((form) => form.ref === event.form.ref)) {
              side.forms.push(newForm(event.form));
              fold('made', false);
            }
            openQuiz(event.form.ref);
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
            if (conversation?.id === id) conversation.context = event.context;
            loadPanel(id);
            break;
          case 'error':
            current.error = event.message;
            break;
          case 'tool_requests':
            void answerFolderCalls(event, turnFolder);
            break;
        }
        scrollDown();
      }
    } finally {
      current.streaming = false;
    }
  }

  /** The end of a stream we were reading: ready for the next question, unless we left for another conversation. */
  async function finished(mine: AbortController, id: string | null): Promise<void> {
    conversations.changed++;
    if (id) void loadGoal(id); // a goal ends or pauses with its stream: the line says how
    if (id && subs.length) void loadSubs(id); // a stopped answer stops its sub agents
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
    if (latest && conversationId === id) conversation = latest;
  }

  /** Opens a folder on this computer for this conversation: the browser's picker, read-only, with a budget set in the chip. */
  async function pickFolder(): Promise<void> {
    try {
      const handle = await (window as any).showDirectoryPicker({ mode: 'read' }) as FileSystemDirectoryHandle;
      folder = { id: crypto.randomUUID(), name: handle.name, handle, budgetMb: '', conversation: conversationId };
    } catch (error) {
      if ((error as Error).name !== 'AbortError') toast((error as Error).message, 'error');
    }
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

  /** The conversation a first message (or a first /goal) goes into: made now, with what the new-conversation page holds, and opened. */
  async function startConversation(): Promise<string> {
    const made = await api.post('/v1/conversations', { incognito: fresh.incognito, local_only: fresh.local_only, model: fresh.model, project: projectId ?? undefined, packs: fresh.packs, mode: fresh.mode ?? undefined });
    skipReload = made.id;
    fresh.mode = null; // the next new chat starts without a mode of its own again
    go('/chat/' + made.id);
    conversation = made;
    return made.id as string;
  }

  async function send(text = draft, forkOf: number | null = null, carried?: { name: string; data: string }[]): Promise<void> {
    if (isGoalCommand(text) && forkOf === null && !carried) return runGoal(goalArgs(text), text === draft); // a goal command is never a message for the model
    if (conversation?.archived || loadError) return; // a conversation that did not load takes no message
    if (busy && waiting && forkOf === null && !carried) return interject(text);
    if (busy || (!text.trim() && !attached.length)) return;
    busy = true;
    const mine = new AbortController();
    controller = mine;
    const files = carried ?? await Promise.all(attached.map(async (file) => ({ name: file.name, data: await fileToBase64(file) })));
    let id = conversationId;
    let current: Message | undefined;
    const granted = folder;
    try {
      id ??= await startConversation();
      if (granted && !granted.conversation) granted.conversation = id;
      turnFolder = granted;
      if (forkOf !== null) {
        const index = messages.findIndex((message) => message.id === forkOf);
        if (index >= 0) messages = messages.slice(0, index);
      }
      const user = yours(text, commandOf(text, commands) ? text : undefined); // a command is drawn as one at once, as it is when the history is read back
      user.upload = files;
      user.attachments.push(...files.map((file) => ({ name: file.name })));
      const answer = blank('assistant');
      answer.question = user;
      answer.streaming = true;
      messages.push(user, answer);
      current = messages[messages.length - 1];
      draft = '';
      attached = [];
      scrollDown(true);
      // keep_running: the answer goes on if this page is closed or left, and is followed again from where it is
      const body = {
        message: text, conversation: id, attachments: files, timezone: zone, fork_of: forkOf ?? undefined, keep_running: true,
        folder: granted ? { id: granted.id, name: granted.name, budget_bytes: budgetBytes(granted.budgetMb) } : undefined,
      };
      await follow(stream('POST', '/v1/chat/stream', body, mine.signal), user, current, id);
      current.streaming = false;
      messages = [...messages];
    } catch (error) {
      if ((error as Error).name !== 'AbortError') toast((error as Error).message, 'error');
    } finally {
      if (current) current.streaming = false;
      turnFolder = null;
      finished(mine, id);
    }
  }

  /** A message written while her answer waits: sent at once and drawn at once, and she reads it at the wait point (never in the middle of a sentence).
   *  Text only. The server refuses (409) when she is not waiting any more: the message goes back in the box. */
  async function interject(text: string): Promise<void> {
    const id = conversationId;
    if (!id || !text.trim()) return;
    if (attached.length) {
      toast('A message written while Clara waits carries text only: send the files when she has answered.', 'info');
      return;
    }
    const ref = crypto.randomUUID();
    messages.push(Object.assign(yours(text), { heard: 'sent' as const }));
    const user = messages[messages.length - 1];
    unread.set(ref, user);
    draft = '';
    scrollDown(true);
    try {
      await api.post(`/v1/conversations/${id}/run/messages`, { message: text, ref });
    } catch (error) {
      unread.delete(ref);
      messages.splice(messages.findIndex((item) => item.key === user.key), 1);
      draft = text;
      toast(error instanceof ApiError && error.status === 409 ? 'Clara is not waiting any more: send your message when she has answered.' : (error as Error).message, error instanceof ApiError && error.status === 409 ? 'info' : 'error');
    }
  }

  /** Follow the answer Clara is still giving in a conversation we opened: the page was closed, or left, while she worked. */
  async function attach(id: string, found: any, history: any[], said = ''): Promise<void> {
    busy = true;
    const mine = new AbortController();
    controller = mine;
    let current: Message | undefined;
    try {
      const events = stream('GET', `/v1/conversations/${id}/run`, undefined, mine.signal);
      const first = await events.next();
      if (first.done || first.value.type !== 'resume') return;
      // The question is already drawn when the stored history ends with it (the server keeps it from the send): once, not twice
      const resumed: string = first.value.message;
      let kept = messages.at(-1)?.role === 'user' && isKeptQuestion(history.at(-1), resumed);
      // A goal's run says all its turns again, from its first question: what the history holds before that question is drawn, the rest comes from the stream
      const began = goalRunStart(history, resumed);
      if (began >= 0 && began < history.length - 1) {
        draw(found, history.slice(0, began), []);
        kept = false;
      }
      const user = kept ? messages[messages.length - 1] : yours(resumed, goalLine(resumed) ?? undefined);
      for (const name of first.value.attachments ?? []) {
        if (!user.attachments.some((file) => file.name === name)) user.attachments.push({ name });
      }
      const answer = blank('assistant');
      answer.question = user;
      answer.streaming = true;
      if (!kept) messages.push(user);
      if (said) messages.push(lineOf(said));
      messages.push(answer);
      current = messages[messages.length - 1];
      scrollDown(true);
      await follow(events, user, current, id);
      current.streaming = false;
      messages = [...messages];
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        // not an answer we can follow (it ended just now, or it is not kept running): what is stored is what there is
        if (conversationId === id) draw(found, history, found.approvals ?? []);
      } else if ((error as Error).name !== 'AbortError') toast((error as Error).message, 'error');
    } finally {
      if (current) current.streaming = false;
      finished(mine, id);
    }
  }

  /** Stop the answer. It goes on without us, so it is told to stop; then what it had said is read back, marked as cut. */
  async function stop(): Promise<void> {
    const id = conversationId;
    outbox = [];
    pendingAsk = null;
    waiting = false;
    if (id) await api.del(`/v1/conversations/${id}/run`).catch(() => {});
    controller?.abort();
    if (id) await refresh(id).catch(() => {});
    if (id) await loadGoal(id); // paused, « stopped by you »
  }

  /** A reply that failed or was cut off can be tried again: its question is asked again (a new version when it is stored). */
  // The last message, by reference: a reply reads this rather than its place in the list, which changes as older messages are
  // drawn above it (a place in the list would make every reply run again at each step)
  const last = $derived(messages.at(-1));

  function canRetry(message: Message): boolean {
    const question = message.question;
    if (busy || question?.role !== 'user' || question.line || !(message.error || message.interrupted)) return false;
    return question.id !== undefined || message === last; // a question not stored: the reply after it is dropped
  }

  async function retry(message: Message): Promise<void> {
    const question = message.question;
    if (!question) return;
    const stored = question.id !== undefined; // a stored question carries its documents in its content: none sent again
    const at = messages.findIndex((item) => item.key === question.key);
    if (!stored && at >= 0) messages = messages.slice(0, at);
    await send(resendOf(question), question.id ?? null, stored ? [] : (question.upload ?? []));
  }

  async function switchVersion(message: Message, step: number): Promise<void> {
    if (!message.versions || !message.version) return;
    const target = message.versions[message.version - 1 + step];
    if (target === undefined) return;
    await api.post(`/v1/conversations/${conversationId}/version`, { message_id: target });
    load(conversationId);
  }

  async function summarise(): Promise<void> {
    if (loadError) return;
    try {
      const done = await api.post(`/v1/conversations/${conversationId}/compact`, {});
      toast(`Summarised: ${Math.round(done.before)}% → ${Math.round(done.after)}%`, 'ok');
      load(conversationId);
    } catch (error) {
      toast((error as Error).message, 'error');
    }
  }

  async function setModel(model: string): Promise<void> {
    if (loadError) return;
    if (!conversationId) {
      fresh.model = model;
      return;
    }
    conversation = { ...conversation, ...(await api.patch(`/v1/conversations/${conversationId}`, { model })) };
  }

  function pick(event: Event): void {
    const input = event.target as HTMLInputElement;
    addFiles([...(input.files ?? [])]);
    input.value = '';
  }

  // The server's limits (FEATURES.md, section 16), checked here so a refusal says why before anything is sent
  const MAX_FILES = 4;
  const MAX_TOTAL = 34_000_000;
  const MB = 1_000_000;

  function tooBig(file: File): string {
    const animated = file.type === 'image/gif' || file.type === 'image/webp';
    const limit = file.type.startsWith('image/') ? (animated ? 30 * MB : 8 * MB) : 30 * MB;
    return file.size > limit ? `${file.name} is too big: ${limit / MB} MB at most.` : '';
  }

  function addFiles(files: File[]): void {
    const kept: File[] = [];
    for (const file of files) {
      const problem = tooBig(file);
      if (problem) toast(problem, 'error');
      else kept.push(file);
    }
    const next = [...attached, ...kept];
    if (next.length > MAX_FILES) toast(`${MAX_FILES} files at most per message.`, 'error');
    const chosen = next.slice(0, MAX_FILES);
    if (chosen.reduce((sum, file) => sum + file.size, 0) > MAX_TOTAL) {
      toast(`The files of one message may weigh ${MAX_TOTAL / MB} MB in all: send them in several messages.`, 'error');
      return;
    }
    attached = chosen;
  }

  /** Switch a special tool on or off: saved with the conversation, or kept for the one about to start. */
  async function togglePack(id: string): Promise<void> {
    if (loadError) return;
    const next = activePacks.includes(id) ? activePacks.filter((item) => item !== id) : [...activePacks, id];
    if (!conversationId) {
      fresh.packs = next;
      return;
    }
    try {
      conversation = { ...conversation, ...(await api.patch(`/v1/conversations/${conversationId}`, { packs: next })) };
    } catch (error) {
      toast((error as Error).message, 'error');
    }
  }

  async function chooseProject(id: number | null): Promise<void> {
    if (loadError) return;
    if (!conversationId) {
      chosenProject = id;
      return;
    }
    try {
      conversation = { ...conversation, ...(await api.patch(`/v1/conversations/${conversationId}`, { project: id ?? 0 })) };
      conversations.changed++; // the rail lists it under its new project
    } catch (error) {
      toast((error as Error).message, 'error');
    }
  }

  const packLabel = (id: string): string => packList.find((pack) => pack.id === id)?.label ?? id;

  // ---- the "/" menu, the command drawn in the box, and the line under the box (lib/skills.ts) ----------------------------------------
  let commands = $state<Command[]>([]); // what this conversation can type after a slash: its skills (the global ones and those of its project) and Clara's own commands
  let box = $state<HTMLTextAreaElement>();
  let mirror = $state<HTMLElement>(); // the layer behind the box that draws the command (see the textarea below)
  let caret = $state(0);
  let menuAt = $state(0);
  let menuShut = $state(false); // Escape, or the box lost the focus: shut until you type again
  let hintPacks = $state<Chip[]>([]); // the packs the skill under the box needs, as the server says they stand in this conversation
  let hintCalls = 0;
  let hintFor = ''; // the skill the chips belong to: another skill clears them at once, the same one keeps them while they are read again
  // the project whose commands the menu lists (null: a conversation that is still loading does not know its project yet)
  const skillsFor = $derived(conversationId && !conversation ? null : String(projectId ?? 'none'));
  const slash = $derived(slashWord(draft, caret));
  const rows = $derived(slash && !menuShut ? filterSkills(commands, slash.query) : []);
  const at = $derived(Math.min(menuAt, rows.length - 1));
  const hinted = $derived(commandOf(draft, commands));
  const styled = $derived(mirrorOf(draft, commands)); // a text that starts with a command is drawn by the mirror; any other is the plain box
  const chips = $derived(chipsFor(hintPacks, activePacks, !!conversationId));
  // the box is a combobox only while a "/word" can be completed, so that it stays the plain text box it was the rest of the time
  const combo = $derived(!!slash && commands.length > 0);

  async function loadCommands(): Promise<void> {
    const where = skillsFor;
    if (where === null) return;
    try {
      const found = (await api.get('/v1/commands', { project: where })).commands;
      if (where === skillsFor) commands = found;
    } catch {
      /* the menu is a convenience: the box still sends what you type */
    }
  }

  const sizer = typeof document === 'undefined' ? null : document.createElement('canvas').getContext('2d');
  /** The name is drawn in the monospace font, but the caret is placed by the box's own font: the name is spaced out (or in) to the width the box gives it, so that
   *  what follows it lines up with the caret. Inside the name the caret may be a pixel off. 0.88 is the size of `.command-name` (app.css). */
  function spacing(name: string): number {
    if (!sizer || !box) return 0;
    const style = getComputedStyle(box);
    sizer.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
    const own = sizer.measureText(name).width;
    sizer.font = `${0.88 * parseFloat(style.fontSize)}px ${style.getPropertyValue('--font-mono')}`;
    return (own - sizer.measureText(name).width) / name.length;
  }

  // Once per conversation (per project, which is what decides what it can run); again when the page gets the focus back (a skill may have been added elsewhere)
  $effect(() => {
    void skillsFor;
    commands = [];
    untrack(loadCommands);
  });

  // The packs of the skill under the box: read again when the skill, a pack or the mode changes (a click on an off chip changes a pack)
  $effect(() => {
    const skill = hinted;
    const where = skillsFor;
    void activePacks.join(',');
    void mode.mode;
    untrack(() => {
      const mine = ++hintCalls;
      if (hintFor !== (skill?.name ?? '')) {
        hintFor = skill?.name ?? '';
        hintPacks = [];
      }
      if (skill?.kind !== 'skill' || where === null) {
        hintPacks = [];
        return;
      }
      api.get(`/v1/skills/${encodeURIComponent(skill.name)}/status`, conversationId ? { conversation: conversationId } : { project: where })
        .then((found) => { if (mine === hintCalls) hintPacks = found.packs; })
        .catch(() => { if (mine === hintCalls) hintPacks = []; });
    });
  });

  /** An off pack of the skill is switched on for this conversation, as the "+" menu does: the server never does it by itself. */
  function switchOn(id: string): void {
    if (!activePacks.includes(id)) void togglePack(id);
  }

  function pickCommand(command: Command): void {
    const next = insertSkill(draft, command.name);
    draft = next.text;
    caret = next.caret;
    menuAt = 0;
    tick().then(() => {
      box?.focus();
      box?.setSelectionRange(next.caret, next.caret);
    });
  }

  const moved = (): void => {
    caret = box?.selectionStart ?? draft.length;
  };

  function typed(): void {
    moved();
    menuAt = 0;
    menuShut = false;
  }

  function keydown(event: KeyboardEvent): void {
    if (rows.length && !event.isComposing) {
      const key = menuKey(event.key, event.shiftKey, rows.map((row) => row.name), at, slash?.query ?? '');
      if (key) {
        event.preventDefault();
        if ('to' in key) menuAt = key.to;
        else if ('pick' in key) pickCommand(rows[key.pick]);
        else menuShut = true;
        return;
      }
    }
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      send();
    }
  }

  function drop(event: DragEvent): void {
    event.preventDefault();
    dragging = false;
    if (loadError) return; // a conversation that did not load takes no file
    addFiles([...(event.dataTransfer?.files ?? [])]);
  }

  function paste(event: ClipboardEvent): void {
    const files = [...(event.clipboardData?.files ?? [])];
    if (files.length) addFiles(files);
  }

  /** The box you write in grows with what you write (and with the faded arguments the mirror draws after a command), up to its CSS max-height. */
  function autosize(node: HTMLTextAreaElement, _value: unknown) {
    const fit = () => {
      node.style.height = 'auto';
      node.style.height = `${Math.max(node.scrollHeight, mirror?.scrollHeight ?? 0)}px`;
    };
    fit();
    return { update: () => queueMicrotask(fit) };
  }

  function greeting(): string {
    const hour = new Date().getHours();
    return hour < 5 ? 'Hello' : hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening';
  }

  const percent = $derived(conversation?.context?.percent ?? 0);

  // On a phone the panel is a drawer over the page: the keys go into it when it opens (the page behind is inert)
  $effect(() => {
    if (showPanel && narrow.rail) tick().then(() => document.querySelector<HTMLElement>('.side-panel .side-head button')?.focus());
  });

  // A request of a sub agent is answered (here or on another client): its card stops saying it asks you
  $effect(() => {
    void live.refresh;
    const id = conversationId;
    if (id) untrack(() => { if (subs.length) void loadSubs(id); });
  });

  // Approve all next belongs to the conversation on screen: the server keeps it for 30 minutes, so it is read again when one opens
  $effect(() => {
    void live.refresh;
    loadGrants(conversationId ?? null);
  });
</script>

<!-- Escape closes the panel when it is a drawer over the page (a phone) and the keys are in it -->
<svelte:window onfocus={loadCommands} onkeydown={(event) => { if (event.key === 'Escape' && showPanel && narrow.rail && event.target instanceof Element && event.target.closest('.side-panel')) closePanel(); }} />

{#snippet callDetail(asked: Shown)}
  {@const call = settle(asked, settled)}
  {@const read = call.result === undefined ? null : withoutWarnings(call.result)}
  <div class="call-detail">
    <!-- a reader's WARNING line is shown under the result, not in it: the result is clipped when it is long, and the warning must never be -->
    <div><div class="call-key">Given</div><pre>{JSON.stringify(call.arguments, null, 2)}</pre></div>
    <div><div class="call-key">Returned</div>
      {#if read}<pre>{read.text}</pre>{:else}<p class="small muted">{call.running ? 'Still running…' : 'Not kept.'}</p>{/if}</div>
    {#each read?.warnings ?? [] as warning}<p class="call-warning" role="note"><Icon name="warn" size={14} /><span>{warning}</span></p>{/each}
  </div>
{/snippet}

{#snippet files(message: Message)}
  <div class="chips notes">{#each message.attachments as file}<span class="chip" title={file.chars ? `${file.chars.toLocaleString()} characters, sent with the message` : undefined}><Icon name="clip" size={14} /><span class="name">{file.name}</span></span>{/each}</div>
{/snippet}

{#snippet callLine(call: Shown)}
  {@const said = note(settle(call, settled))}
  <span class="run-summary"><b>{said.label}</b>{said.detail ? ` ${said.detail}` : ''}</span>
  {#if said.outcome}<span class={tagOf(said.outcome)}>{OUTCOME_TAGS[said.outcome]}</span>{/if}
  {#if call.granted}<span class="tag warn" title="Allowed by Approve all next">auto-approved</span>{/if}
  {#if call.running}<span class="spin" aria-hidden="true"></span>{/if}
{/snippet}

<section class="chat" aria-label="Conversation">
  <header class="page-head chat-head">
    <button class="ghost icon-btn open-rail" aria-label="Open navigation" onclick={() => (ui.rail = true)}><Icon name="menu" /></button>
    <h1 class="title">{conversation?.title || (conversationId ? 'Conversation' : 'New conversation')}</h1>
    {#if conversation?.parent}<a class="flag parent" href={'#/chat/' + conversation.parent} title="Back to the conversation that started this sub agent"><Icon name="left" size={16} /><span>Parent<span class="more">{' '}conversation</span></span></a>{/if}
    {#if projectName}<a class="flag" href={'#/projects/' + projectId} title="Open the project"><Icon name="folder" size={16} />{projectName}</a>{/if}
    {#if conversation?.incognito}<span class="flag"><Icon name="incognito" size={16} />Incognito</span>{/if}
    {#if conversation?.local_only}<span class="flag"><Icon name="home" size={16} />Local only</span>{/if}
    {#if conversation?.dictation}<span class="flag" title="Dictated: a microphone put words into this conversation"><Icon name="mic" size={16} />Dictation</span>{/if}
    {#if conversation?.tainted}
      <button type="button" class="flag taint" aria-label="Outside content" aria-expanded={taintOpen} aria-controls={taintOpen ? 'taint-note' : undefined}
        title={taintNote} onclick={() => (taintOpen = !taintOpen)}><Icon name="shield_warn" size={16} /><span>Outside<span class="more">{' '}content</span></span></button>
    {/if}
    {#if !conversationId}
      <label class="flag" title="No facts read or written; deleted 24 hours after its last message"><Checkbox bind:checked={fresh.incognito} />Incognito</label>
      <label class="flag" title="Local models only; nothing leaves your machines"><Checkbox bind:checked={fresh.local_only} />Local only</label>
    {/if}
    {#if conversation?.context}
      <span class="context" class:hot={percent >= 80} title={`${conversation.context.tokens.toLocaleString()} of ${conversation.context.window.toLocaleString()}${conversation.context.assumed ? ' (assumed)' : ''} tokens`}>
        <svg class="ring" viewBox="0 0 36 36" width="22" height="22" aria-hidden="true">
          <circle class="track" cx="18" cy="18" r="15" pathLength="100" />
          <circle class="fill" cx="18" cy="18" r="15" pathLength="100" stroke-dasharray={`${Math.max(0, Math.min(100, percent))} 100`} />
        </svg>
        <span>{percent}%<span class="label">{' of the context'}</span></span>
      </span>
      <button class="ghost icon-btn" title="Summarise the conversation to free the context" aria-label="Summarise" onclick={summarise} disabled={busy || !!loadError}>
        <Icon name="compress" size={18} />
      </button>
    {/if}
    {#if cards}
      <button class="ghost panel-toggle" aria-label={showPanel ? 'Close the side panel' : 'Open the side panel'} aria-expanded={showPanel}
        title="Files, notes, quizzes, sub agents and the plan of this conversation" onclick={togglePanel}>
        <Icon name="panel" size={18} /><span class="count">{cards}</span>
      </button>
    {/if}
  </header>
  {#if conversation?.tainted && taintOpen}<p class="taint-note" id="taint-note">{taintNote}</p>{/if}

  <div class="chat-body">
  <div class="chat-main" inert={showPanel && narrow.rail}>

  <div class="messages" bind:this={scroller} onscroll={onScroll}>
    <div class="messages-inner" data-count={messages.length}>
      {#if loadError}
        <div class="welcome" role="alert">
          <Mark size={56} />
          <h2 class="greeting">This conversation did not load</h2>
          <p>{loadError}</p>
          <button class="primary" onclick={() => load(conversationId)}>Try again</button>
        </div>
      {:else if !messages.length}
        <div class="welcome">
          <Mark size={56} />
          <h2 class="greeting">{greeting()}</h2>
          <p>Ask Clara anything. The files and notes she writes are saved in your workspace and listed in the side panel; she hands one over with a card at the end of her answer.</p>
          {#if !models.default}
            <div class="flag-notes" role="status">
              <p class="flag-note"><Icon name="chip" size={16} /><span>No default model is chosen yet, so Clara cannot answer. <a href="#/models">Choose one on Models</a> (a local Ollama model, or one of the providers whose key you add under Admin &gt; Secrets).</span></p>
            </div>
          {/if}
          {#if !conversationId && (fresh.incognito || fresh.local_only)}
            <div class="flag-notes" role="status">
              {#if fresh.incognito}<p class="flag-note"><Icon name="incognito" size={16} />Incognito: no facts are read or written, and the conversation is deleted 24 hours after its last message.</p>{/if}
              {#if fresh.local_only}<p class="flag-note"><Icon name="home" size={16} />Local only: only local models answer; nothing leaves your machines.</p>{/if}
            </div>
          {/if}
        </div>
      {:else}
        <div class="window" bind:this={windowEl} style:padding-top={`${range.padTop}px`} style:padding-bottom={`${range.padBottom}px`}>
          {#each shown as message (message.key)}
            <div class="slot" use:measure={message.key}>
        {#if message.line}
          <!-- a goal's message, or what /goal answered: a thin line across the conversation, not a bubble you wrote -->
          <div class="line-note" class:note={message.line.note} title={message.line.text}><span>{message.line.text}</span></div>
        {:else if message.role === 'user'}
          <div class="msg user">
            <div class="body">
              {#if editing === message.id}
                <div class="edit">
                  <textarea rows="3" bind:value={editText} aria-label="Your question"></textarea>
                  {#if message.documents?.length}{@render files(message)}<span class="small muted">The files are sent again with it.</span>{/if}
                  <div class="row">
                    <button class="small" onclick={() => (editing = null)}>Cancel</button>
                    <button class="primary small" onclick={() => { const id = editing; editing = null; send(repack(editText, message.documents ?? []), id); }}>Send edited</button>
                  </div>
                </div>
              {:else}
                {#if message.quiz}
                  <div class="bubble quiz-bubble"><span class="quiz-label">{message.quiz.label}</span>
                    {#if message.quiz.body}<div class="markdown" use:markdown={message.quiz.body}></div>{/if}</div>
                {:else if message.shown?.trim()}<div class="bubble markdown" use:markdown={message.command ? drawn(message.shown) : message.shown}></div>{/if}
                {#if message.attachments.length}
                  {@render files(message)}
                {/if}
                {#if message.heard}<div class="reply-notes" role="status"><span>{message.heard === 'sent' ? 'Written during a wait: Clara reads it at the wait point.' : 'Read at the wait point.'}</span></div>{/if}
                {#if !message.quiz && (message.versions || (message.id && !busy))}
                  <div class="msg-actions">
                    {#if message.versions}
                      <button class="ghost" aria-label="Previous version" onclick={() => switchVersion(message, -1)} disabled={message.version === 1}><Icon name="left" size={16} /></button>
                      <span>{message.version}/{message.versions.length}</span>
                      <button class="ghost" aria-label="Next version" onclick={() => switchVersion(message, 1)} disabled={message.version === message.versions.length}><Icon name="chevron" size={16} /></button>
                    {/if}
                    {#if message.id && !busy}
                      <button class="ghost" title="Ask again" aria-label="Ask again" onclick={() => send(resendOf(message), message.id!)}><Icon name="refresh" size={16} /></button>
                      <button class="ghost" title="Edit" aria-label="Edit" onclick={() => { editing = message.id!; editText = message.shown ?? message.content; }}><Icon name="edit" size={16} /></button>
                    {/if}
                  </div>
                {/if}
              {/if}
            </div>
          </div>
        {:else}
          <div class="msg assistant" class:live={message.streaming}>
            <div class="who"><Mark size={30} /></div>
            <div class="body">
              <div class="parts">
                {#if message.thinking}
                  <div class="run" class:open={message.thinkingOpen}>
                    <button class="run-head" aria-expanded={!!message.thinkingOpen} onclick={() => (message.thinkingOpen = !message.thinkingOpen)}>
                      <Icon name="chevron" size={14} /><span class="run-summary">{message.streaming && !message.parts.length ? 'Thinking…' : 'Thought it through'}</span>
                    </button>
                    {#if message.thinkingOpen}<div class="thinking-text">{message.thinking}</div>{/if}
                  </div>
                {/if}
                {#each message.parts as part, p (p)}
                  {#if part.kind === 'text'}
                    <div class="markdown" use:markdown={part.text}></div>
                  {:else if part.kind === 'run'}
                    <div class="run" class:open={part.open}>
                      <button class="run-head" aria-expanded={part.open} onclick={() => (part.open = !part.open)}>
                        <Icon name="chevron" size={14} />
                        {#if part.calls.length === 1}
                          {@render callLine(part.calls[0])}
                        {:else}
                          {@const shown = part.calls.map((call) => settle(call, settled))}
                          <span class="run-summary">{summary(shown)}</span>
                          {#each problems(shown) as bad (bad.outcome)}<span class={tagOf(bad.outcome)}>{bad.count} {OUTCOME_TAGS[bad.outcome]}</span>{/each}
                          {#if part.calls.some((call) => call.running)}<span class="spin" aria-hidden="true"></span>{/if}
                        {/if}
                      </button>
                      {#if part.open}
                        {#if part.calls.length === 1}
                          {@render callDetail(part.calls[0])}
                        {:else}
                          <div class="run-list">
                            {#each part.calls as call, c (c)}
                              <div>
                                <button class="run-head" aria-expanded={!!call.open} onclick={() => (call.open = !call.open)}>
                                  <Icon name={note(call).icon} size={14} />{@render callLine(call)}
                                </button>
                                {#if call.open}{@render callDetail(call)}{/if}
                              </div>
                            {/each}
                          </div>
                        {/if}
                      {/if}
                    </div>
                  {:else if part.kind === 'approval'}
                    <ApprovalCard approval={part.approval} allowGrant={part.approval.conversation === conversationId} />
                  {:else}
                    {@const made = side.forms.find((item) => item.ref === part.form.ref)}
                    <button class="quiz-chip" onclick={() => openQuiz(part.form.ref)} aria-label={`Open the quiz ${part.form.title || ''} in the side panel`.trim()}>
                      <Icon name="quiz" size={18} />
                      <span class="info"><strong>{part.form.title || 'Quiz'}</strong>
                        <span>{part.form.questions.length} questions{made && made.progress.summary.answered ? ` · ${made.progress.summary.answered} answered` : ''} · open in the panel</span></span>
                      <Icon name="chevron" size={16} />
                    </button>
                  {/if}
                {/each}
                {#if message.streaming && !message.parts.length && !message.thinking}<span class="waiting" role="status" aria-label="Clara is answering"></span>{/if}
                {#each message.presented as card (card.ref ?? card.path)}<PresentCard {card} />{/each}
              </div>
              {#if message.compacting}
                <div class="compacting" role="status"><span class="spin" aria-hidden="true"></span><span>Compacting the conversation…</span></div>
              {/if}
              {#if message.notes.length}
                <div class="reply-notes">{#each message.notes as line}<span>{line}</span>{/each}</div>
              {/if}
              {#if message.error}<div class="failed-note"><Icon name="warn" size={18} /><span>{message.error}</span></div>{/if}
              {#if canRetry(message)}
                <div class="retry"><button class="small" onclick={() => retry(message)}><Icon name="refresh" size={16} /> Try again</button></div>
              {/if}
            </div>
          </div>
        {/if}
            </div>
          {/each}
        </div>
      {/if}
    </div>
  </div>

  <div class="composer" class:drop={dragging} role="group" aria-label="Write to Clara"
    ondragover={(event) => { event.preventDefault(); dragging = true; }} ondragleave={() => (dragging = false)} ondrop={drop}>
    <div class="composer-frame">
      <GoalLine {goal} pending={goalPending} onStop={stop} onCommand={(text) => runGoal(text)} />
      {#if waitsFor.length}
        <p class="composer-hint" role="status" aria-live="polite">{waitingLine(waitsFor)}</p>
      {/if}
      {#if conversation?.archived}
        <p class="composer-hint" role="status">This conversation is archived: you can read it, but it takes no new message.
          <button type="button" class="link" onclick={unarchive}>Unarchive</button></p>
      {/if}
      {#if pendingAsk}
        {#key pendingAsk.id}
          <AskQuestions ask={pendingAsk} onDone={() => (pendingAsk = null)} />
        {/key}
      {/if}
      <div class="composer-inner">
        {#if rows.length}<SkillMenu {rows} {at} projects={projectList} onPick={pickCommand} />{/if}
        {#if activePacks.some((id) => id !== 'web') || !activePacks.includes('web')}
          <div class="chips" aria-label="Tools of this conversation">
            {#each activePacks.filter((id) => id !== 'web') as id (id)}
              <span class="chip"><Icon name={packList.find((pack) => pack.id === id)?.icon ?? 'sparkle'} size={14} /><span class="name">{packLabel(id)}</span>
                <button aria-label={`Switch off ${packLabel(id)}`} onclick={() => togglePack(id)}><Icon name="close" size={14} /></button></span>
            {/each}
            {#if !activePacks.includes('web')}<span class="chip"><Icon name="globe" size={14} /><span class="name">No web search</span>
              <button aria-label="Switch web search back on" onclick={() => togglePack('web')}><Icon name="close" size={14} /></button></span>{/if}
          </div>
        {/if}
        {#if attached.length}
          <div class="chips">
            {#each attached as file, index}
              <span class="chip"><Icon name="clip" size={14} /><span class="name">{file.name}</span>
                <button aria-label={`Remove ${file.name}`} onclick={() => attached.splice(index, 1)}><Icon name="close" size={14} /></button></span>
            {/each}
          </div>
        {/if}
        {#if folder}
          <div class="chips">
            <span class="chip folder-chip" title="A folder on your computer: Clara walks it and reads what she needs. Only this conversation.">
              <Icon name="folder" size={14} /><span class="name">{folder.name}</span>
              <label class="folder-budget">budget <input type="number" min="0" max="100" step="0.5" inputmode="decimal" placeholder="1"
                bind:value={folder.budgetMb} aria-label="How many MB of file content Clara may read from this folder (empty: the default)" /> MB</label>
              <button aria-label={`Close the folder ${folder.name}`} title="Close the folder" onclick={() => (folder = null)}><Icon name="close" size={14} /></button>
            </span>
          </div>
        {/if}
        <!-- A text that starts with a command is drawn by the layer behind the box (same font, padding and wrapping): the name in the accent colour, the arguments the
             command expects faded after it. The box itself keeps the text, the caret and the selection, and is what is sent: its own letters are transparent only then. -->
        <div class="box">
          {#if styled}
            <div class="mirror" aria-hidden="true" bind:this={mirror}><span class="command-name" style:letter-spacing={`${spacing(styled.name)}px`}>{styled.name}</span>{styled.rest}<span class="faded">{styled.faded}</span></div>
          {/if}
          <textarea rows="1" placeholder={waiting ? 'Clara is waiting: write to her' : conversation?.parent ? 'Write to this sub agent' : 'Write to Clara'} aria-label="Your message" bind:value={draft} use:autosize={[draft, styled]} bind:this={box} class:mirrored={!!styled}
            role={combo ? 'combobox' : undefined} aria-autocomplete={combo ? 'list' : undefined} aria-haspopup={combo ? 'listbox' : undefined}
            aria-expanded={combo ? rows.length > 0 : undefined} aria-controls={rows.length ? 'skill-menu' : undefined}
            aria-activedescendant={rows.length ? optionId(rows[at].name) : undefined}
            onkeydown={keydown} onkeyup={moved} onclick={moved} oninput={typed} onfocus={() => (menuShut = false)} onblur={() => (menuShut = true)}
            onscroll={() => { if (mirror && box) mirror.scrollTop = box.scrollTop; }}
            onpaste={paste} disabled={!!conversation?.archived || !!loadError}></textarea>
        </div>
        <div class="composer-bar">
          <PlusMenu packs={packList} active={activePacks} projects={projectList} project={projectId} disabled={!!loadError} onFiles={() => picker?.click()}
            onFolder={pickFolder} {folderSupported} onToggle={togglePack} onProject={chooseProject} />
          <input type="file" multiple hidden bind:this={picker} onchange={pick} />
          <ModeSelect value={mode.own} effective={mode.mode} follows={followed} label="Mode" onchange={setMode} small disabled={!!loadError} />
          <select class="model-select" aria-label="Model" disabled={!!loadError} value={conversationId ? conversation?.model ?? '' : fresh.model}
            onchange={(event) => setModel((event.target as HTMLSelectElement).value)}>
            <option value="">Default model ({models.default || 'none'})</option>
            {#each models.models as model (model.ref)}<option value={model.ref}>{model.ref}</option>{/each}
          </select>
          <MicButton conversation={conversationId} disabled={!!conversation?.archived || !!loadError} onAnswer={dictated} />
          {#if !busy || waiting}
            <button class="send" title={waiting ? 'Send: Clara reads it at the wait point' : 'Send'} aria-label="Send" disabled={!!conversation?.archived || !!loadError || (!draft.trim() && !attached.length)} onclick={() => send()}><Icon name="send" /></button>
          {/if}
          {#if busy}
            <button class="send stop" title={compacting ? 'Stop compacting' : 'Stop'} aria-label={compacting ? 'Stop compacting' : 'Stop'} onclick={stop}><Icon name="stop" /></button>
          {/if}
        </div>
      </div>
      {#if hinted && chips.length}<SkillHint {chips} onOn={switchOn} />{/if}
      <p class="composer-hint">Enter sends, Shift+Enter starts a new line.{commands.length ? ' Type / for commands.' : ''} Drop or paste files to attach them (4 at most).</p>
    </div>
  </div>
  <GrantBar />
  </div>
  {#if showPanel && conversationId}
    <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions (Escape closes the panel too) -->
    <div class="side-scrim" onclick={closePanel} aria-hidden="true"></div>
    <aside class="side-panel" aria-label="Made in this conversation">
      <SidePanel conversation={conversationId} {plan} subAgents={subs} files={side.files} notes={side.notes} forms={side.forms} bind:quiz onClose={closePanel} onSend={tell} onProgress={progressed} />
    </aside>
  {/if}
  </div>
</section>
