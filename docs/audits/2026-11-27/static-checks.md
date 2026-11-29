# Static checks — 2026-11-27

Run by the audit's static-check agent; see [README.md](README.md). The pytest run kept about 1.2 GB under its `--basetemp` while it ran, which is likely why the earlier release run left 1.3 GB in the temp volume.


Read-only run. Each section gives the exact command, the pass/fail result, counts, and key lines. Raw outputs stayed in the audit session's scratch folder; they are not kept here.

## 1. ruff (main)
- Command: `cd clara/main && .venv/bin/ruff check --no-cache src tests scripts`
- Result: PASS, exit 0, "All checks passed!"

## 2. vulture (main)
- Command: `.venv/bin/vulture src/clara src/clara_discord --min-confidence 80` did not run. The launcher's shebang points to a missing interpreter, `~/clara-rebuild/.venv/bin/python`. Ran instead: `.venv/bin/python -m vulture src/clara src/clara_discord --min-confidence 80` (same installed package, vulture 2.16).
- Result: 1 finding, exit 3
- `src/clara/egress.py:58: unused variable 'into' (100% confidence)`
- Raw output: `<audit>/vulture_raw.txt`

## 3. mypy (main)
- Command: `.venv/bin/mypy src/clara --ignore-missing-imports --no-incremental --cache-dir=/dev/null`
- Result: FAIL (expected, noisy), exit 1. 157 errors in 46 files, checked 205 source files. The brief expected about 86 known errors, so the count is higher than expected. Not checked whether the extra errors are new.
- By code: union-attr 49, type-var 25, arg-type 21, index 12, attr-defined 10, assignment 10, operator 6, misc 6, func-returns-value 6, var-annotated 5, valid-type 3, return-value 1, no-redef 1, list-item 1, dict-item 1, annotation-unchecked 1.
- 20 that look most like real bugs:
  1. `src/clara/timeutil.py:97` unsupported "-" with None (operator)
  2. `src/clara/llm/openai.py:281` tuple[int, ...] assigned to tuple[int, int, int] (assignment)
  3. `src/clara/llm/openai.py:326` name "found" already defined on line 323 (no-redef)
  4. `src/clara/llm/openai.py:341` "Known | None" target of indexed assignment (index)
  5. `src/clara/llm/openai.py:345` "Known | None" not indexable and used with "in" (index, operator)
  6. `src/clara/connectors/github.py:91-93` "error" assigned outside except, then read after deletion (misc)
  7. `src/clara/connectors/web.py:105,107` public_address gets "str | int", returns it as str (arg-type, return-value)
  8. `src/clara/gate/approvals.py:409` Allowances.add gets "str | None" (arg-type)
  9. `src/clara/gate/approvals.py:479` "Row | None" indexed (index)
  10. `src/clara/gate/approvals.py:490-532` `Approvals.list` used as a type, list iterated (valid-type, attr-defined)
  11. `src/clara/agent/turn.py:1166` gather over a generator of coroutines (arg-type)
  12. `src/clara/agent/turn.py:1180` "CallResult" has no attribute "startswith" (attr-defined)
  13. `src/clara/agent/turn.py:1479` "list[Any] | None" indexed (index)
  14. `src/clara/agent/subagents.py:366,367` one_line gets "Any | None" (arg-type)
  15. `src/clara/tools/base.py:275,293,302,340,365,419,428,432` Audit.record gets **dict[str, str] where int is expected (arg-type, 8 sites)
  16. `src/clara/api/admin.py:202` aclosing given AsyncIterator | None (type-var)
  17. `src/clara/api/admin.py:350` "Mirror | None" has no attribute "status" (union-attr)
  18. `src/clara/skills/store.py:170` "Row | None" indexed (index)
  19. `src/clara/connectors/school_watch.py:324,425-429` possibly-None dict/list indexed (index, arg-type)
  20. `src/clara/cli/chat.py:280` None used with "+" (operator)
- Raw output: `<audit>/mypy_raw.txt`

## 4. pytest (main)
- Command: `cd clara/main && .venv/bin/python -m pytest -q -p no:cacheprovider --basetemp=/dev/shm/clara-pytest-audit`
- Result: PASS, exit 0. "2281 passed, 2 skipped in 286.15s (0:04:46)". No failures and no errors.
- Temp files went to `/dev/shm/clara-pytest-audit`, which has been removed.
- Note: a first attempt failed because /tmp hit its disk quota. The rerun uses `--basetemp=/dev/shm/clara-pytest-audit` as instructed.

## 5. web/ (Svelte)
- node_modules exists.
- `npx --no-install tsc --noEmit -p .`: PASS, exit 0, no output.
- `npx --no-install svelte-check`: PASS, exit 0. "COMPLETED 201 FILES 0 ERRORS 0 WARNINGS 0 FILES_WITH_PROBLEMS".
- `npm audit --omit=dev`: exit 1. 1 low severity vulnerability: katex 0.11.0 - 0.18.1, "Existing prototype pollution can bypass trust restrictions" (GHSA-238p-pmpm-9mq7), in node_modules/katex. Fix: katex@0.19.1, a breaking change.
- `npm audit`: exit 1. Same single low-severity finding (katex). No other findings.
- Raw output: `<audit>/web_tsc.txt`, `<audit>/web_svelte_check.txt`, `<audit>/web_audit_prod.txt`, `<audit>/web_audit.txt`

## 6. coucou_copy
- node_modules exists. The `check` script is `"tsc --noEmit && npm test"`. The `test` script is `"node --test \"tests/*.test.mjs\" && node scripts/i18n-keys.mjs"`.
- `npx --no-install tsc --noEmit`: FAILS as the bin (`sh: tsc: Permission denied`, exit 127). Ran `node node_modules/typescript/bin/tsc --noEmit` instead, which is a shim requiring lib/tsc.js. Result: PASS, exit 0, no output.
- `node --test tests/*.test.mjs`: FAIL, exit 1. 12 tests, 5 pass, 7 fail. Failing: address, approval-queue, clara-map, claude-session, dictation, palette, phone-map. Cause: `ERR_UNKNOWN_FILE_EXTENSION` for `.ts` imports, e.g. `src/core/address.ts`, `src/source/queue.ts`, `src/source/clara-map.ts`. Node is v22.22.1. Retrying with `node --experimental-strip-types` gives `ERR_NO_TYPESCRIPT` ("Node.js is not compiled with TypeScript support"), so this Node cannot run these tests. This is an environment or test-harness problem, not a verified code defect.
- `npm test` gives the same result: exit 1, 12 tests, 5 pass, 7 fail.
- `node scripts/i18n-keys.mjs`: PASS, exit 0. "ok: 349 strings, all translated".
- `npm audit`: PASS, exit 0, "found 0 vulnerabilities".
- Raw output: `<audit>/coucou_tsc.txt`, `<audit>/coucou_test.txt`, `<audit>/coucou_npmtest.txt`, `<audit>/coucou_test_strip.txt`, `<audit>/coucou_i18n.txt`, `<audit>/coucou_audit.txt`

## 7. cargo
- Command: `which cargo`
- Result: skipped: not installed. `which cargo` printed nothing (exit 1).

## 8. TODO / FIXME / XXX / HACK counts
- Search: `grep -rnE 'TODO|FIXME|XXX|HACK'` over *.py, *.ts, *.svelte, *.js, *.mjs, *.rs, *.kt. Excludes node_modules, target, dist, .venv, .git, and .dev (main).
- main: 2 total. Files: `tests/test_folder_tools.py` (1), `tests/schoolworld.py` (1).
- coucou_copy: 3 total. Files: `tests/claude-session.test.mjs` (1), `android/tools/dev-desktop.mjs` (1), `android/app/src/test/kotlin/com/coucou/android/TranslationsTest.kt` (1).
- Both lists are shorter than 10 files, so all of them are shown.
- Markdown files were not searched (not in the include list), so docs TODOs are not counted.
- Raw output: `<audit>/todo_main.txt`, `<audit>/todo_coucou.txt`
