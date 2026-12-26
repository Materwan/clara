// What the chat page draws of a conversation: the message model, and the stored history grouped into it. Used by the page
// (pages/Chat.svelte) and by the answer stream (answer.svelte.ts).

import { type Document, unpack } from './documents';
import { goalLine } from './goal';
import { type Presented } from './panel.svelte';
import { quizMessage } from './qcm';
import { isCommand, typedCommand } from './skills';
import { type Call } from './tools';

export type Shown = Call & { open?: boolean };
// Clara's reply in the order she made it: text, runs of tool calls (calls with no text between them), requests, forms
export type Part =
  | { kind: 'text'; text: string }
  | { kind: 'run'; calls: Shown[]; open: boolean }
  | { kind: 'approval'; approval: any }
  | { kind: 'form'; form: any };
export type Message = {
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
export const blank = (role: Message['role'], content = ''): Message => ({ key: ++keys, role, content, attachments: [], parts: [], presented: [], notes: [] });
/** A line in the conversation that is not a message: what a /goal command answered. Not stored, so a reload leaves it out. */
export const lineOf = (text: string): Message => Object.assign(blank('user'), { line: { text, note: true } });

/** Your message as the site draws it: your words in the bubble, a chip for each document in it. `said`: what the server says you typed, for a skill command. */
export function yours(content: string, said?: string): Message {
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
const INTERRUPTED = '[This answer was interrupted'; // the note the server stores at the end of a reply cut off (turn.py)

export function addText(message: Message, text: string): void {
  const last = message.parts.at(-1);
  if (last?.kind === 'text') last.text += text;
  else message.parts.push({ kind: 'text', text });
}

export function addCall(message: Message, call: Shown): void {
  if (SILENT.has(call.name)) return;
  const last = message.parts.at(-1);
  if (last?.kind === 'run') last.calls.push(call);
  else message.parts.push({ kind: 'run', calls: [call], open: false });
}

/** The first call of that name still waiting for its result (several calls of a round may run at once). */
export function openCall(message: Message, name: string, running: boolean): Shown | undefined {
  for (const part of message.parts) {
    if (part.kind !== 'run') continue;
    const call = part.calls.find((item) => item.name === name && (running ? item.running : item.result === undefined));
    if (call) return call;
  }
  return undefined;
}

export function group(history: any[], waiting: any[]): Message[] {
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
