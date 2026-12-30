// The main types the site declares against the answers recorded from the real server (web/sandbox/fixtures/contract.json,
// written by scripts/sandbox_record.py; web/sandbox/README.md). Each sample is put in a TypeScript file held in memory, as a
// literal of its declared type, and the compiler judges it. A field the server adds is fine; a declared field it no longer
// sends, or sends with another type or an unknown word of a union, fails here.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const web = fileURLToPath(new URL('..', import.meta.url));
const { routes, events } = JSON.parse(readFileSync(`${web}sandbox/fixtures/contract.json`, 'utf8'));

/** What `pick` finds in the answers to the routes that match. */
const answers = (route, pick) => Object.entries(routes).filter(([key]) => route.test(key)).flatMap(([, answer]) => (answer.body && pick(answer.body)) || []);
const said = (type, pick) => events.filter((event) => event.type === type).flatMap((event) => pick(event) ?? []);
const conversation = (part) => new RegExp(`^GET /v1/conversations/c[0-9a-f]+/${part}$`);

// [the module of src/lib, the declared type, the samples of it]
const CONTRACT = [
  ['plan', 'Plan', [...answers(conversation('plan'), (body) => body.plan), ...said('plan', (event) => event.plan)]],
  ['goal', 'Goal', answers(conversation('goal'), (body) => body.goal)],
  ['subagents', 'SubAgent', answers(conversation('sub-agents'), (body) => body.sub_agents)],
  ['qcm', 'Form', answers(conversation('panel'), (body) => body.forms)],
  ['panel.svelte', 'PanelFile', answers(conversation('panel'), (body) => body.files)],
  ['panel.svelte', 'Presented', said('present', ({ type, ...card }) => card)],
  ['grants.svelte', 'Grant', answers(conversation('grants'), (body) => body.grants)],
  ['skills', 'Command', answers(/^GET \/v1\/commands\?/, (body) => body.commands)],
  ['skills', 'Skill', answers(/^GET \/v1\/skills$/, (body) => body.skills)],
  ['notifications', 'Notification', answers(/^GET \/v1\/notifications\?/, (body) => body.notifications)],
  ['modes', 'ToolInfo', answers(/^GET \/v1\/modes$/, (body) => body.tools)],
  ['modes', 'Line', answers(/^GET \/v1\/modes\/./, (body) => body.verdicts)],
  ['modes', 'Effective', answers(/^GET \/v1\/modes\/./, (body) => body.effective)],
  ['dictation', 'Client', answers(/^GET \/v1\/dictation\/clients\/\w+$/, (body) => body)],
  ['dictation', 'Answer', answers(/^POST \/v1\/dictation$/, (body) => body)],
];

/** The compiler's complaints about these samples of these types. */
function judge(contract) {
  const file = `${web}tests/contract.virtual.ts`;
  const source = [
    'type Loose<T> = T extends (infer U)[] ? Loose<U>[] : T extends object ? { [K in keyof T]: Loose<T[K]> } & { [more: string]: unknown } : T;',
    ...contract.map(([module, type], n) => `import type { ${type} as T${n} } from '../src/lib/${module}';`),
    ...contract.map(([, type, samples], n) => `export const ${type}_${n}: Loose<T${n}>[] = ${JSON.stringify(samples)};`),
  ].join('\n');
  const config = ts.readConfigFile(`${web}tsconfig.json`, ts.sys.readFile).config;
  const { options } = ts.parseJsonConfigFileContent({ ...config, include: [] }, ts.sys, web);
  const host = ts.createCompilerHost(options);
  const { getSourceFile, fileExists, readFile } = host;
  host.getSourceFile = (name, version, ...rest) => (name === file ? ts.createSourceFile(name, source, version) : getSourceFile(name, version, ...rest));
  host.fileExists = (name) => name === file || fileExists(name);
  host.readFile = (name) => (name === file ? source : readFile(name));
  const program = ts.createProgram([file], options, host);
  return ts.getPreEmitDiagnostics(program, program.getSourceFile(file)).map((found) => {
    const line = found.file ? source.split('\n')[found.file.getLineAndCharacterOfPosition(found.start).line] : '';
    return `${/export const (\w+?)_\d/.exec(line)?.[1] ?? line}: ${ts.flattenDiagnosticMessageText(found.messageText, ' ')}`;
  });
}

test('the declared types match what the server sends', () => {
  const empty = CONTRACT.filter(([, , samples]) => samples.length === 0).map(([, type]) => type);
  assert.deepEqual(empty, [], 'no sample to check these against: record one in scripts/sandbox_record.py');
  assert.deepEqual(judge(CONTRACT), []);
});

test('a wrong answer is seen', () => {
  const [plan] = CONTRACT[0][2];
  const wrong = (sample) => judge([['plan', 'Plan', [sample]]]).length > 0;
  assert.equal(wrong({ ...plan, added: 1 }), false);
  assert.equal(wrong({ ...plan, title: 2 }), true);
  assert.equal(wrong({ ...plan, title: undefined }), true);
  assert.equal(wrong({ ...plan, steps: [{ ...plan.steps[0], status: 'paused' }] }), true);
});
