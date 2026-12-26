// The words of the tool lines, asked for once. Until they are there, and for a tool the server does not know, a line
// is named by its tool. Reading a name of a $state object is tracked even while it is missing: the lines redraw.

import { api } from './api';
import { useNotes } from './tools';

const table = $state<Parameters<typeof useNotes>[0]>({});
useNotes(table);

let loaded = false;

export async function loadToolNotes(): Promise<void> {
  if (loaded) return;
  const { tools } = await api.get('/v1/tools');
  for (const [name, tool] of Object.entries<any>(tools)) table[name] = tool.note;
  loaded = true;
}
