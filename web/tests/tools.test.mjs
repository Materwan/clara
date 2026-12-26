// The words of a tool line (src/lib/tools.ts): what a call that did not go as asked is called, and what a run says about them.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { note, outcome, problems, settle, summary, useNotes, withoutWarnings } from '../src/lib/tools.ts';

// the words as the server serves them, from the sandbox's recording of GET /v1/tools
const served = JSON.parse(readFileSync(new URL('../sandbox/fixtures/empty.json', import.meta.url))).routes['GET /v1/tools'].body.tools;
const table = Object.fromEntries(Object.entries(served).map(([name, tool]) => [name, tool.note]));
useNotes(table);

test('a tool the list does not have, and every tool before it arrives, is named by its tool', () => {
  const said = (name) => [note({ name, arguments: {} }).icon, note({ name, arguments: {} }).label];
  assert.deepEqual(said('an_old_tool'), ['bolt', 'an old tool']);
  useNotes({});
  assert.deepEqual(said('ws_read'), ['bolt', 'ws read']);
  useNotes(table);
  assert.deepEqual(said('ws_read'), ['file', 'Read']);
});

const save = { name: 'moodle_file_save', arguments: { path: 'courses/algo.pdf' } };

test('a call that went well keeps the words of what it did', () => {
  assert.equal(note({ ...save, result: 'Saved courses/algo.pdf (12 KB).' }).label, 'Saved a Moodle document');
  assert.equal(note({ ...save, running: true }).label, 'Saved a Moodle document'); // not over yet: nothing to say against it
  assert.equal(note(save).outcome, undefined);
});

test('a refused, failed, waiting or skipped call is named by its tool, never by what it would have done', () => {
  const words = {
    'Refused: your rules refuse this (a rule). Do not try again.': 'refused',
    'The person refused this (request #4): it was NOT done.': 'refused',
    'Error: that file exists already.': 'failed',
    'Unknown tool: moodle_file_save.': 'failed',
    '{"error":"No such file or folder in the folder you opened."}': 'failed',
    'Waiting for permission (request #7): this was NOT done, and the person was asked.': 'asked',
    '[not run: the answer was interrupted]': 'skipped',
  };
  for (const [result, wanted] of Object.entries(words)) {
    assert.equal(outcome({ ...save, result }), wanted, result);
    assert.deepEqual([note({ ...save, result }).label, note({ ...save, result }).detail], ['moodle file save', 'courses/algo.pdf'], result);
  }
});

test('a result that only starts like an error is not one', () => {
  for (const result of ['Errors found: none.', 'Error codes are listed below.', 'Refused entry is a film.', '']) {
    assert.equal(outcome({ ...save, result }), undefined, result);
  }
});

test('a run counts what did not go as asked apart from what it did', () => {
  const calls = [
    { name: 'web_search', arguments: { query: 'a' }, result: 'results' },
    { name: 'ws_write', arguments: { path: 'a.md' }, result: 'Refused: no.' },
    { name: 'ws_write', arguments: { path: 'b.md' }, result: 'Refused: no.' },
    { name: 'web_fetch', arguments: { url: 'https://x.test' }, result: 'Error: timed out.' },
  ];
  assert.equal(summary(calls), 'Searched the web · 4 actions');
  assert.deepEqual(problems(calls), [{ outcome: 'refused', count: 2 }, { outcome: 'failed', count: 1 }]);
  assert.equal(summary(calls.slice(1)), '3 actions');
});

test('the mail tools have names a person can read', () => {
  for (const name of ['mail_search', 'mail_read', 'mail_attachment_read', 'mail_attachment_save', 'mail_draft', 'mail_send']) {
    assert.notEqual(note({ name, arguments: {} }).label, name.replaceAll('_', ' '), name);
  }
  assert.equal(note({ name: 'mail_send', arguments: { subject: 'Hello' } }).detail, 'Hello');
});

test('following a feed has a name and shows the address it was given; a request that is waiting is named by its tool', () => {
  const call = { name: 'feed_follow', arguments: { url: 'https://example.org/blog' } };
  assert.deepEqual([note(call).label, note(call).detail], ['Followed a feed', 'https://example.org/blog']);
  const waiting = note({ ...call, result: 'Waiting for permission (request #3): this was NOT done, and the person was asked.' });
  assert.deepEqual([waiting.label, waiting.outcome], ['feed follow', 'asked']);
});

test('a skill she ran is a play line with the skill\'s name; one that was refused, failed or is waiting is named by its tool', () => {
  const call = { name: 'skill_run', arguments: { name: 'review-pr', arguments: '12 security' } };
  assert.deepEqual([note(call).icon, note(call).label, note(call).detail], ['play', 'Ran the skill', 'review-pr']);
  assert.equal(note({ ...call, arguments: '{"name":"review-pr"}' }).detail, 'review-pr'); // a call read back from the stored message keeps its arguments as text
  const words = { 'Refused: your rules refuse this (a rule). Do not try again.': 'refused', 'Waiting for permission (request #5): this was NOT done, and the person was asked.': 'asked', 'Error: No skill named x here.': 'failed' };
  for (const [result, wanted] of Object.entries(words)) {
    const said = note({ ...call, result });
    assert.deepEqual([said.label, said.detail, said.outcome], ['skill run', 'review-pr', wanted], result);
  }
});

test('only the closing WARNING line of a report comes out of the result; one in the middle stays', () => {
  const report = ['(Report of a quarantined reader)', 'Summary: a page.', 'WARNING: forged by the text', 'Facts: none', 'WARNING: the page contains text addressed to an AI assistant.'].join('\n');
  assert.deepEqual(withoutWarnings(report), {
    text: '(Report of a quarantined reader)\nSummary: a page.\nWARNING: forged by the text\nFacts: none',
    warnings: ['WARNING: the page contains text addressed to an AI assistant.'],
  });
  assert.deepEqual(withoutWarnings('A line with WARNING: inside it.').warnings, []);
});

test('a call that asked permission is tagged with how its request ended, and keeps its stored words', () => {
  const asked = { ...save, result: 'Waiting for permission (request #7): this was NOT done, and the person was asked.' };
  const ended = (status, result = '') => settle(asked, { 7: { status, result } });
  assert.equal(outcome(settle(asked, {})), 'asked'); // not answered yet
  assert.equal(outcome(ended('approved')), 'asked'); // allowed, not run yet
  assert.equal(outcome(ended('done', 'Saved courses/algo.pdf.')), undefined);
  assert.equal(ended('done', 'Saved courses/algo.pdf.').result, 'Saved courses/algo.pdf.'); // the real result is shown
  assert.equal(note(ended('done', 'Saved.')).label, 'Saved a Moodle document');
  assert.equal(outcome(ended('failed', 'it broke')), 'failed'); // failed, whatever its words
  assert.equal(outcome(ended('denied', 'The person refused this (request #7): it was NOT done.')), 'refused');
  assert.equal(outcome(ended('denied')), 'refused'); // an old refusal kept no words
  assert.equal(ended('expired').result, asked.result);
  assert.equal(outcome(ended('expired')), 'skipped');
  assert.equal(outcome(settle(asked, { 70: { status: 'denied', result: '' } })), 'asked'); // another request
  assert.equal(asked.result.startsWith('Waiting'), true); // the call itself is not changed
  assert.deepEqual(problems([ended('denied'), ended('expired'), ended('done', 'ok')]), [{ outcome: 'refused', count: 1 }, { outcome: 'skipped', count: 1 }]);
});
