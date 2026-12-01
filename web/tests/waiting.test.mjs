// The line that says what Clara waits for (src/lib/waiting.ts): one line, the first three items, then how many more.
import assert from 'node:assert/strict';
import test from 'node:test';

import { waitingLine } from '../src/lib/waiting.ts';

test('nothing waited for draws no line', () => {
  assert.equal(waitingLine([]), '');
});

test('an approval and a sub agent are named in one line', () => {
  const items = [{ kind: 'sub_agent', id: 'c1', title: 'Read the docs', position: 2, total: 3 }, { kind: 'approval', id: '12' }];
  assert.equal(waitingLine(items), 'Clara waits for: sub agent « Read the docs » (2 of 3) · approval #12');
});

test('past three items the line says how many more', () => {
  const items = ['1', '2', '3', '4', '5'].map((id) => ({ kind: 'approval', id }));
  assert.equal(waitingLine(items), 'Clara waits for: approval #1 · approval #2 · approval #3 · +2 more');
});
