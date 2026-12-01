// The line above the box while Clara's answer waits for background work (the `waiting` event, agent/background.py):
// « Clara waits for: sub agent « X » (2 of 3) · approval #12 », the first three items, then « +N more ».

/** One thing she waits for. A sub agent's `position` and `total` say which of the ones started it is. */
export type WaitItem = { kind: string; id: string; title?: string; position?: number; total?: number };

const SHOWN = 3;

function item(waited: WaitItem): string {
  if (waited.kind === 'approval') return `approval #${waited.id}`;
  const which = waited.position && waited.total ? ` (${waited.position} of ${waited.total})` : '';
  return `sub agent « ${waited.title || waited.id} »${which}`;
}

/** The words of the line; '' when she waits for nothing (no line). */
export function waitingLine(items: WaitItem[]): string {
  if (!items.length) return '';
  const more = items.length - SHOWN;
  return `Clara waits for: ${[...items.slice(0, SHOWN).map(item), ...(more > 0 ? [`+${more} more`] : [])].join(' · ')}`;
}
