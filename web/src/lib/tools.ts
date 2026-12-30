// What Clara did, in words: one line per tool call, and one line for a run of them (calls with no text between).

// tool → [icon, what she did, the argument that says what about], as each tool declares it (GET /v1/tools). The page
// hands over its own object with `useNotes` and fills it when the list arrives.
let notes: Record<string, [string, string, string?]> = {};

export function useNotes(table: typeof notes): void {
  notes = table;
}

// granted: the Approve all next that allowed it; ended: how the request it waited for ended (settle), null when it was done
export type Call = { name: string; arguments: any; result?: string; running?: boolean; granted?: number; ended?: Outcome | null };

/** How a call that is over did not go: read from the words of its result, which the server writes (tools/base.py, gate/approvals.py). */
export type Outcome = 'failed' | 'refused' | 'asked' | 'skipped';
export const OUTCOME_TAGS: Record<Outcome, string> = { failed: 'failed', refused: 'refused', asked: 'asked permission', skipped: 'not run' };

export function outcome(call: Call): Outcome | undefined {
  if (call.running || call.result === undefined) return undefined;
  if (call.ended !== undefined) return call.ended ?? undefined;
  const text = call.result.trimStart();
  if (/^(Refused: |The person refused this )/.test(text)) return 'refused';
  if (text.startsWith('Waiting for permission')) return 'asked';
  if (text.startsWith('[not run')) return 'skipped';
  if (/^(Error: |Unknown tool: )/.test(text) || text.startsWith('{"error"')) return 'failed';
  return undefined;
}

/** How requests ended, by number: GET /v1/conversations/{id} `settled`, then the live `approval_resolved` events. */
export type Settled = Record<string, { status: string; result: string }>;
const ENDED: Record<string, Outcome | null> = { done: null, failed: 'failed', denied: 'refused', expired: 'skipped' };

/** A call whose stored words still say it waits for permission, shown as its request ended. The stored words stay: Clara reads them. */
export function settle(call: Call, settled: Settled): Call {
  const asked = call.result?.trimStart().match(/^Waiting for permission \(request #(\d+)\)/);
  const ended = asked ? settled[asked[1]] : undefined;
  if (!ended || !(ended.status in ENDED)) return call; // still waiting (or approved and not run yet)
  return { ...call, result: ended.result || call.result, ended: ENDED[ended.status] }; // an old refusal or an expiry kept no words
}

/** The line that stays when a question of `ask` got no yes (refused, dismissed, expired): the call lines are folded, and
 *  the card of an answered request is gone after a reload. Read from the words the server writes. */
export function askTrace(call: Call, settled: Settled): string {
  if (call.name !== 'ask' || call.result === undefined) return '';
  const text = call.result.trimStart();
  if (text.startsWith('The person dismissed')) return 'You dismissed Clara’s question.';
  if (text.startsWith('The person did not answer in time')) return 'Clara’s question expired without an answer.';
  const asked = text.match(/^Waiting for permission \(request #(\d+)\)/);
  const ended = asked ? settled[asked[1]] : undefined;
  if (!ended || (ended.status !== 'denied' && ended.status !== 'expired')) return '';
  let args = call.arguments;
  try {
    if (typeof args === 'string') args = JSON.parse(args);
  } catch {
    args = {};
  }
  const tool = typeof args?.action === 'string' ? 'the action' : (args?.action?.tool ?? 'the action');
  if (ended.status === 'expired') return `Question expired: Clara did not run ${tool}.`;
  if (ended.result.startsWith('This request')) return `Question withdrawn: Clara did not run ${tool}.`;
  return `You refused: Clara did not run ${tool}.`;
}

const words = (name: string): string => name.replaceAll('_', ' ');

/** A call that did not go as asked is named by its tool, not by what it would have done: « Saved… » must not stand over a refusal. */
export function note(call: Call): { icon: string; label: string; detail: string; outcome?: Outcome } {
  const [icon, label, key] = notes[call.name] ?? ['bolt', words(call.name)];
  const bad = outcome(call);
  let args = call.arguments;
  if (typeof args === 'string') {
    try {
      args = JSON.parse(args);
    } catch {
      args = {};
    }
  }
  const raw = key && args && typeof args[key] === 'string' ? args[key].trim() : '';
  return { icon, label: bad ? words(call.name) : label, detail: raw.length > 80 ? raw.slice(0, 79) + '…' : raw, outcome: bad };
}

/** The result without its closing WARNING: lines (the reader's report ends with its warning): the page shows them apart, never clipped.
 *  A WARNING: line anywhere else is the text's own and stays in the result. */
export function withoutWarnings(result: string): { text: string; warnings: string[] } {
  const lines = result.split('\n');
  const warnings: string[] = [];
  while (lines.length && lines[lines.length - 1].startsWith('WARNING:')) warnings.unshift(lines.pop() as string);
  return { text: lines.join('\n'), warnings };
}

/** What did not go as asked in a run of calls, for the tags beside its summary: « 1 failed », « 2 refused ». */
export function problems(calls: Call[]): { outcome: Outcome; count: number }[] {
  const found = new Map<Outcome, number>();
  for (const call of calls) {
    const bad = outcome(call);
    if (bad) found.set(bad, (found.get(bad) ?? 0) + 1);
  }
  return [...found].map(([bad, count]) => ({ outcome: bad, count }));
}

/** "Searched the web ×2, read a page · 3 actions" (the calls that did not go as asked are left out of the kinds: they have tags) */
export function summary(calls: Call[]): string {
  const counts = new Map<string, number>();
  for (const call of calls) {
    if (outcome(call)) continue;
    const kind = note(call).label.replace(/ (for|about|to)$/, '');
    counts.set(kind, (counts.get(kind) ?? 0) + 1);
  }
  const kinds = [...counts].map(([kind, n], index) => {
    const text = index ? kind.charAt(0).toLowerCase() + kind.slice(1) : kind;
    return n > 1 ? `${text} ×${n}` : text;
  });
  const shown = kinds.length > 3 ? [...kinds.slice(0, 3), '…'].join(', ') : kinds.join(', ');
  return `${shown ? shown + ' · ' : ''}${calls.length} actions`;
}
