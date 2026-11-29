# Structure review — 2026-11-28

A review of how the code is organised, written after the audit of 2026-11-27 ([README.md](README.md)). The findings say what is wrong in one place; this page says which parts of the structure keep producing them, and what would change that, grouped by the size of the change.

- **Code read:** Clara `main` at `e4918e4` (v1.8.1), the same commit as the audit. Island and Android code were not re-read: what is said about them comes from the audit's reports and [codebase-map.md](codebase-map.md).
- **How:** the audit's summary, map and static checks, then measurements on the code (file and package sizes, relative imports between packages, the `Services` fields, where `Tool` objects are built, where `settled_by_you` is used). The 14 finding reports were not re-read one by one.
- **Nothing was changed** in the code. The changes below are proposals; the ones the owner keeps are in [TODO.md](../../../TODO.md), « The code's structure: what to change ».

## What is good (keep it)

| What | Where | Why it matters |
|---|---|---|
| **One door per concern.** Every conversation goes through `Agent.turn()`; every tool call through `Toolbox.call` → `Gate.decide`; authentication through the middleware, before routing; every workspace file through `workspace/paths.py`. | `agent/turn.py`, `tools/base.py`, `api/middleware.py`, `workspace/paths.py` | A defect stays in one place, and a rule is enforced once. Most of the 286 findings are local because of this. |
| **Optional parts are really optional.** `build_services` → `wire` → each part's `install(s)`, which sets its `Services` attribute to `None` when it is off. | `app.py` | A part can be off without dead branches in the others. |
| **Disciplined persistence.** Append-only numbered migrations checked at import, a backup before migrating, `transaction()` (BEGIN IMMEDIATE), three stores of configuration that never mix (settings, runtime knobs, secrets). | `db/`, `settings.py`, `runtime.py`, `secrets/` | All 41 migrations ran in order on a scratch database; no collision on `main`. |
| **Guardrails that are tests.** FEATURES.md is tested against the code; ruff with `S` and `ASYNC` passes; 2,281 tests pass with fakes for the model, Gmail and the school sites; `tsc` and `svelte-check` pass. | `tests/test_docs.py`, `pyproject.toml`, `tests/fakes.py` | A missing name or a blocking call in `async def` is caught before review. |
| **Subprocesses** are argv lists, stopped on timeout and on cancellation. **Time-driven services** share one loop shape. | `ops/backups.py::_stop`, `timekeeping/dueloop.py` | No shell injection class; one place for the watchdog. |
| **Written reasons.** DECISIONS, NON-GOALS, the threat model, and the map's list of the one shared helper per concern. | `docs/` | A change can be checked against a recorded reason. |

## What needs improvement

1. **Imports go the wrong way, and nothing checks the direction.**
   - The core imports optional layers: `gate/modes.py` imports `packs.registry` inside functions (lines 219, 231, 431) to dodge an import cycle (`packs` imports `gate` at the top, 10 times).
   - `memory/conversations.py:21` and `knowledge/projects.py:22` import `mirror.clock` (the Discord mirror).
   - `ops/door.py:26` imports `api.door`.
   - `connectors` and `automations` import each other (8 and 2 imports).
   - Each new feature can add a cycle, and the lazy imports hide it.
2. **`Services` is one object that holds everything.** 65 fields; 17 of them are typed `Any` (`workspace`, `provenance`, `sandbox`, `vault`, `packs`, `web`, `feeds`, `connectors`, `connections`, `github_snapshots`, `tailscale`, `events_door`, `backups`, `dictation`, `updater`, `discord`, `monitors`). Seven of them alone are used 134 times as `s.<name>`, unseen by mypy. mypy is not enforced and its count went from about 86 to 157 errors (static-checks.md), some of them real bugs (`agent/turn.py:1180`, `gate/approvals.py:479`).
3. **Very large files.**

   | File | Lines | Findings in it |
   |---|---|---|
   | `src/clara/agent/turn.py` | 1,780 | AGT-1, AGT-5 |
   | `web/src/pages/Chat.svelte` | 1,650 | WEB-5, WEB-6, WEB-11 |
   | `src/clara/automations/service.py` | 1,460 | AUT-4, AUT-9, AUT-10 |
   | `src/clara_discord/bot.py` | 1,330 | OPS-1, OPS-14 |
   | `src/clara/connectors/mail_tools.py` | 1,081 | |
   | `src/clara/console.py` | 811 | API-23 |

4. **A tool can live in seven packages** (`tools/`, `packs/`, `connectors/`, `knowledge/vault/`, `workspace/`, `skills/`, `agent/`), and the pack registry holds only names. The lists that must follow the toolbox drift: the mirror's `LABELS` lacks 44 tools, the web's `NOTES` 16 (DUP-13, PAK-30).
5. **Files in the wrong folder.** `connectors/forms.py`, `quizzes.py` and `asks.py` (684 lines) are the `qcm` and `ask_questions` stores, not connectors (« by history », says the map).
6. **Leftovers.** `src/clara/triggers/` holds only `__pycache__` and is not tracked by git. The vulture launcher points to `~/clara-rebuild/.venv/bin/python`, which no longer exists. Dead code is listed in AGT-21, API-30, AUT-17, PAK-33, SEC-22.

## What is bad (the structural causes of the worst findings)

| Cause | What it produced | Why it is structural |
|---|---|---|
| **Authorization is written route by route.** Authentication is central, but the approval-scope check (`settled_by_you`) is called in 6 of the 31 API files, while 22 files hold 122 write routes. | API-1 (high: any token makes itself `all`), API-2, the connections writes open to every token. | A new write route is open to every live token unless its author remembers the check. Nothing fails when they forget. |
| **An async server with no rule for slow work.** One event loop, one shared SQLite connection, and no helper or rule for moving CPU or blocking work off the loop. RE2 is a dependency but only `automations/matching.py` uses it. | Theme 4, about 12 findings: SEC-3, DUP-1, PAK-4, PAK-7, CON-14 (regex); API-4, PAK-9, CON-5 (attachments, HTML, PDF); PAK-5, PAK-6, PAK-11, SEC-14 (walks and scans). | Ruff's `ASYNC` catches blocking calls, not CPU work, so each new parser can freeze the server. |
| **Twin tables with no single source.** The same list is written in the server, the web, the island (TS and Rust), the phone (Kotlin) and the fixtures. FastAPI already makes an OpenAPI schema; no client uses it. | ITS-2 / CTR-1 (the island's « Always » is refused every time), CTR-5, CTR-6, CTR-8, ITS-10, DUP-13, API-28 (client names in four places). | A change on the server cannot fail a client's build. Only the shortcut and `sendsTokenInClear` twins have a test that keeps them in step. |
| **What the approval card shows is cut, and each client cuts it its own way.** The approval has no field that holds the whole text of what will run. | SEC-2 / WEB-1, SEC-11, ITS-1, ITS-5, OPS-1, WEB-2, CON-21. | The owner approves something they cannot see whole, on four clients. |
| **No rule for the order of « save » and « tell ».** | AUT-5, CON-13, OPS-10 / CTR-4, OPS-3. | Each service picks an order; a failure between the two loses a reminder, a mail notification or an event. |
| **Taint is a flag of the turn, not of the data.** Every path that starts a turn or moves text must carry it by hand. | AUT-2, AUT-3, AGT-3, CON-4, SEC-16, AGT-6, AGT-9. | Each new path is one more place to forget it. |

## Changes, grouped by size

The IDs are the audit's findings; their reports name the smallest fix.

### Small (hours; about one file and a test each)

- **The audit's « Fix first » list** ([README.md](README.md#fix-first)): SEC-1 (`-c diff.ignoreSubmodules=all`), PAK-2 (secret scan in `vault_edit`), CON-1 (catch `HeaderParseError`), RE2 in `ws_search` and `search_project` (SEC-3, DUP-1, PAK-7), « Always » out of the island (ITS-2 / CTR-1), PAK-1.
- **API-1, the quick half:** `settled_by_you` on every write of `api/admin.py` and `api/models.py`, and on the console's `/tokens`, `/secrets`, `/stop`, `/restart`, `/update`.
- **Leftovers:** delete `src/clara/triggers/`, rebuild the vulture launcher, remove the dead code of AGT-21, API-30, AUT-17, PAK-33, SEC-22.
- **Move** `connectors/forms.py`, `quizzes.py` and `asks.py` out of `connectors/`, next to the tools that use them.
- **A test per twin table**, on the pattern of the shortcut twins: the approval answers of the server and the island, the mirror's `LABELS` and the web's `NOTES` against the toolbox, the client names against `auth/tokens.py::CLIENTS`.

### Medium (days; several modules)

- **Authorization declared, not remembered.** Every write route says which approval scope it needs; a test lists every route of the app (as the FEATURES.md test does) and fails on one that says nothing. Decide on the token's kind, not the `X-Clara-Client` header (API-2). Routes that DECISIONS keeps open to any token (dictating, the chat, `fire` on an untrusted source) stay open by being declared so.
- **Slow work off the loop, one way.** One helper (built on `asyncio.to_thread`) used for attachments, HTML and PDF, vault walks, size walks; RE2 for every regex a model or a stranger supplies. Fixes theme 4.
- **The whole text in the approval.** The server keeps the whole summary for `run_network` and the other outbound classes (`SUMMARY_FULL`); a client that cannot show it whole disables Allow and points to the web site, as the phone already does.
- **Types for `Services`.** Give the 17 `Any` fields their classes (under `TYPE_CHECKING`), then run mypy in CI on a growing list of packages, starting with `gate`, `workspace`, `secrets`, `auth`.
- **One shared helper each** for: the HTTP client with retry (three GitHub clients today, DUP-6, CON-31), HTML to text (CON-6 is in both copies), the JSON object in a model's answer (DUP-2), path normalising (DUP-4), the cut one-line text (25 copies, DUP-3).
- **Save, then tell.** The notification is written in the same transaction as the state; the event cursor is acknowledged after delivery, and the island and phone resume with `after`.
- **Split the four largest files**, each keeping its public face: `Agent` (prompt and fit, tool rounds, waits and approvals, compaction), `automations/service.py` (store, scheduler, run execution), `Chat.svelte` (the stream in a `lib/` module), `bot.py` (approval cards, relay, commands).

### Large (weeks; a design first)

- **An enforced import direction:** core (`db`, `timeutil`, `secrets`, `auth`) → `gate` and `tools` → `memory`, `llm`, `agent` → the optional parts → `api`, `cli`, `ops`. A test or import-linter fails on a wrong import. It needs: pack lookups passed into `gate` instead of imported, the mirror's clock reached through a hook, `SourceEvent` in a neutral module so `connectors` and `automations` stop importing each other.
- **One API contract for every client:** TypeScript (web, island) and Kotlin (phone) types made from the OpenAPI schema FastAPI already serves, or at least one fixture file every client's tests read. Ends theme 6 across both repositories.
- **A pack declares its tools whole**: the tool objects, their labels and their notes in one place; `/v1/packs` serves them, and the mirror and the web read them from there.
- **Taint carried by the data** (rows, files, facts) rather than by the turn. Worth it only if theme 2 keeps producing findings after the fixes of the « Fix first » list.

### Left as it is

- **The single SQLite connection behind a lock.** OPS-4 and PAK-5 come from it, but a pool or a writer queue is a large change for one user. Fix those two where they are.
