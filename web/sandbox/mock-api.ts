// The design sandbox: under `vite --mode sandbox` (npm run sandbox), the /v1 API is answered from the recorded fixtures
// (scripts/sandbox_record.py writes them from the real server), so the page can be looked at and clicked without Clara.
// Only the dev server loads this plugin; the build never does.
//
// What a click does is kept in memory, per scenario, until the dev server restarts: a new conversation, a sent message
// (with the recorded reply to it), a rename, a pin, an archive. Everything else that writes is logged and answers {}.
// A scenario is chosen with ?scenario=full|empty on any page load (kept in a cookie).

import { readFileSync } from 'node:fs';
import type { IncomingMessage, ServerResponse } from 'node:http';
import { fileURLToPath } from 'node:url';
import type { Plugin } from 'vite';

type Answer = { status: number; body: any };
type Recorded = { scenario: string; routes: Record<string, Answer>; turns: { message: string; events: any[] }[] };
type Message = { id: number; role: string; content: string; created_at: string; client?: string };
type Session = { conversations: Map<string, any>; messages: Map<string, Message[]>; next: number };

const SCENARIOS = ['full', 'empty'];
const DEFAULT = 'full';
const FIXTURES = fileURLToPath(new URL('./fixtures/', import.meta.url));
const COOKIE = 'clara_sandbox';
const EVENT_GAP_MS = 40; // a streamed answer comes in pieces, as the real one does
const KEEPALIVE_MS = 15_000;
const CONVERSATION = /^\/v1\/conversations\/(c[0-9a-f]{16})(\/[a-z-]+)?$/;
const EDITABLE = ['title', 'pinned', 'archived', 'model', 'local_only', 'packs'];

const sessions = new Map<string, Session>();
const cursors = new Map<string, number>();
const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
const stamp = () => new Date().toISOString();

function scenarioOf(req: IncomingMessage, url: URL): string {
  const asked = url.searchParams.get('scenario');
  if (asked && SCENARIOS.includes(asked)) return asked;
  const cookie = /(?:^|;\s*)clara_sandbox=([a-z]+)/.exec(req.headers.cookie ?? '')?.[1];
  return cookie && SCENARIOS.includes(cookie) ? cookie : DEFAULT;
}

// read on each request: re-recording (scripts/sandbox_record.py) shows at the next reload, without restarting the server
function recordedOf(name: string): Recorded {
  return JSON.parse(readFileSync(`${FIXTURES}${name}.json`, 'utf8')) as Recorded;
}

function sessionOf(scenario: string): Session {
  let session = sessions.get(scenario);
  if (!session) {
    session = { conversations: new Map(), messages: new Map(), next: 1000 };
    sessions.set(scenario, session);
  }
  return session;
}

function sendJson(res: ServerResponse, status: number, body: unknown): void {
  res.writeHead(status, { 'content-type': 'application/json' });
  res.end(typeof body === 'string' ? body : JSON.stringify(body));
}

function readBody(req: IncomingMessage): Promise<string> {
  return new Promise((resolve) => {
    let text = '';
    req.on('data', (chunk) => (text += chunk));
    req.on('end', () => resolve(text));
    req.on('error', () => resolve(text));
  });
}

/** A new conversation as the server describes one (the fields the page reads). */
function newConversation(title: string, packs: string[] = ['web']): any {
  const id = `c${crypto.randomUUID().replace(/-/g, '').slice(0, 16)}`;
  const now = stamp();
  return {
    id, title, titled_by: 'you', client: 'web', kind: 'chat', pinned: false, project: null, model: '', incognito: false,
    local_only: false, created_at: now, updated_at: now, summarised: false, packs, archived: false, archived_by: '', mode: null,
    parent: null,
    context: { conversation: id, summary: '', messages: 0, tokens: 0, window: 32768, assumed: false, percent: 0 },
    answering: false, tainted: false, dictation: false, files: [], approvals: [],
  };
}

function conversationOf(rec: Recorded, session: Session, id: string): any | undefined {
  return session.conversations.get(id) ?? rec.routes[`GET /v1/conversations/${id}`]?.body;
}

function messagesOf(rec: Recorded, session: Session, id: string): Message[] {
  const recorded: Message[] = rec.routes[`GET /v1/conversations/${id}/messages`]?.body?.messages ?? [];
  return [...recorded, ...(session.messages.get(id) ?? [])];
}

function firstRecordedId(rec: Recorded): string | undefined {
  for (const key of Object.keys(rec.routes)) {
    const found = /^GET \/v1\/conversations\/(c[0-9a-f]{16})$/.exec(key);
    if (found) return found[1];
  }
  return undefined;
}

/** What a conversation answers at `suffix` (mode, grants): its own recorded answer, else the first recorded conversation's, with its id.
 *  A scenario with no conversation borrows the full one's (a new chat in the empty scenario). */
function subResourceOf(rec: Recorded, id: string, suffix: string): unknown | undefined {
  const own = rec.routes[`GET /v1/conversations/${id}${suffix}`];
  if (own) return own.body;
  const source = firstRecordedId(rec) ? rec : recordedOf('full');
  const first = firstRecordedId(source);
  const model = first ? source.routes[`GET /v1/conversations/${first}${suffix}`] : undefined;
  return model ? JSON.parse(JSON.stringify(model.body).split(first as string).join(id)) : undefined;
}

/** The rail's lists: every recorded listing (the variants the page asks for), with what the session changed; filtered by `archived`. */
function listingOf(rec: Recorded, session: Session, url: URL): any[] {
  const seen = new Set<string>();
  const recorded: any[] = [];
  for (const [key, answer] of Object.entries(rec.routes)) {
    if (!key.startsWith('GET /v1/conversations?')) continue;
    for (const item of answer.body?.conversations ?? []) {
      if (!seen.has(item.id)) {
        seen.add(item.id);
        recorded.push(session.conversations.get(item.id) ?? item);
      }
    }
  }
  const made = [...session.conversations.values()].filter((item) => !seen.has(item.id)).reverse();
  const all = [...made, ...recorded];
  const archived = url.searchParams.get('archived') ?? 'no';
  return archived === 'any' ? all : all.filter((item) => (item.archived === true) === (archived === 'yes'));
}

function remember(session: Session, id: string, message: Message): void {
  session.messages.set(id, [...(session.messages.get(id) ?? []), message]);
}

async function chatTurn(req: IncomingMessage, res: ServerResponse, rec: Recorded, session: Session): Promise<void> {
  const body = JSON.parse((await readBody(req)) || '{}');
  let id: string = body.conversation;
  if (!id) {
    const made = newConversation((body.message ?? '').slice(0, 60) || 'New conversation');
    session.conversations.set(made.id, made);
    id = made.id;
  } else if (!conversationOf(rec, session, id)) {
    return sendJson(res, 404, { error: { code: 'not_found', message: 'No such conversation.' } });
  }
  // a scenario with no chat turn recorded (empty) answers with the full one's
  const turns = rec.turns.length > 0 ? rec.turns : recordedOf('full').turns;
  // the recorded turn whose question was sent, else the recorded turns one after the other
  let index = turns.findIndex((turn) => turn.message === body.message);
  if (index < 0) {
    index = (cursors.get(rec.scenario) ?? 0) % turns.length;
    cursors.set(rec.scenario, index + 1);
  }
  const turn = turns[index];
  const titled = session.conversations.get(id);
  if (titled && titled.title === 'New conversation') titled.title = (body.message ?? '').slice(0, 60) || 'New conversation';
  const recordedId = turn.events.find((event) => event.conversation)?.conversation as string | undefined;
  const rename = (event: unknown) => JSON.parse(JSON.stringify(event).split(recordedId ?? '\u0000').join(id));

  remember(session, id, { id: session.next++, role: 'user', content: body.message ?? '', created_at: stamp(), client: 'web' });
  res.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-cache' });
  let reply = '';
  for (const event of turn.events) {
    if (req.destroyed) return;
    const sent = rename(event);
    if (sent.type === 'token') reply += sent.text ?? '';
    if (sent.type === 'done') reply = sent.reply ?? reply;
    res.write(`data: ${JSON.stringify(sent)}\n\n`);
    await sleep(EVENT_GAP_MS);
  }
  remember(session, id, { id: session.next++, role: 'assistant', content: reply, created_at: stamp() });
  res.end();
}

function liveStream(req: IncomingMessage, res: ServerResponse): void {
  res.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-cache', connection: 'keep-alive' });
  res.write(`data: ${JSON.stringify({ type: 'server', state: 'running' })}\n\n`);
  const timer = setInterval(() => res.write(': keepalive\n\n'), KEEPALIVE_MS);
  req.on('close', () => clearInterval(timer));
}

/** The conversation routes the session answers itself. Returns false when the request is not one of them. */
async function conversationRoute(req: IncomingMessage, res: ServerResponse, url: URL, rec: Recorded, session: Session): Promise<boolean> {
  const method = req.method ?? 'GET';
  if (url.pathname === '/v1/conversations') {
    if (method === 'GET') {
      sendJson(res, 200, { conversations: listingOf(rec, session, url) });
      return true;
    }
    if (method === 'POST') {
      const body = JSON.parse((await readBody(req)) || '{}');
      const made = newConversation(body.title || 'New conversation', body.packs ?? ['web']);
      made.mode = body.mode ?? null;
      session.conversations.set(made.id, made);
      sendJson(res, 201, made);
      return true;
    }
    return false;
  }
  if (url.pathname === '/v1/chat/stream' && method === 'POST') {
    await chatTurn(req, res, rec, session);
    return true;
  }
  const found = CONVERSATION.exec(url.pathname);
  if (!found) return false;
  const [, id, suffix = ''] = found;
  if (method === 'PATCH' && suffix === '') {
    const current = conversationOf(rec, session, id);
    if (!current) return sendJson(res, 404, { error: { code: 'not_found', message: 'No such conversation.' } }), true;
    const body = JSON.parse((await readBody(req)) || '{}');
    const changed = { ...current, updated_at: stamp() };
    for (const key of EDITABLE) if (key in body) changed[key] = body[key];
    session.conversations.set(id, changed);
    sendJson(res, 200, changed);
    return true;
  }
  if (method !== 'GET') return false;
  const conversation = conversationOf(rec, session, id);
  if (!conversation) return sendJson(res, 404, { error: { code: 'not_found', message: 'No such conversation.' } }), true;
  if (suffix === '') sendJson(res, 200, conversation);
  else if (suffix === '/messages') sendJson(res, 200, { conversation: id, messages: messagesOf(rec, session, id) });
  else {
    const answer = subResourceOf(rec, id, suffix);
    if (answer === undefined) return sendJson(res, 404, { error: { code: 'not_found', message: `Not recorded in the sandbox: ${suffix}` } }), true;
    sendJson(res, 200, answer);
  }
  return true;
}

export function sandboxApi(): Plugin {
  return {
    name: 'clara-sandbox-api',
    apply: 'serve',
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const url = new URL(req.url ?? '/', 'http://sandbox.local');
        if (url.pathname === '/' || url.pathname === '/index.html') {
          if (url.searchParams.has('scenario')) {
            res.setHeader('set-cookie', `${COOKIE}=${scenarioOf(req, url)}; Path=/; SameSite=Strict`);
          }
          return next();
        }
        if (url.pathname === '/health') return sendJson(res, 200, { status: 'ok' });
        if (!url.pathname.startsWith('/v1/')) return next();

        const scenario = scenarioOf(req, url);
        const rec = recordedOf(scenario);
        const session = sessionOf(scenario);
        const method = req.method ?? 'GET';
        if (method === 'GET' && url.pathname === '/v1/events/stream') return liveStream(req, res);
        if (await conversationRoute(req, res, url, rec, session)) return;
        if (method !== 'GET') {
          console.info(`[sandbox] write ignored: ${method} ${url.pathname}`);
          return sendJson(res, 200, {});
        }

        // the query string is part of the key (sorted by name, as scripts/sandbox_record.py writes it): a list asked
        // with other filters is not the list it was recorded with, so it is never answered with that one
        const query = [...url.searchParams.entries()].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
        const full = new URLSearchParams(query).toString();
        const recorded = rec.routes[full ? `GET ${url.pathname}?${full}` : `GET ${url.pathname}`];
        if (!recorded) {
          console.warn(`[sandbox] not recorded: GET ${url.pathname}${full ? `?${full}` : ''} (run scripts/sandbox_record.py to add it)`);
          return sendJson(res, 404, { error: { code: 'not_found', message: `Not recorded in the sandbox: ${url.pathname}` } });
        }
        return sendJson(res, recorded.status, recorded.body);
      });
    },
  };
}
