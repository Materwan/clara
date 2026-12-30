# AGENTS.md

This file provides guidance to coding agents working in this repository.

Clara is a single-user AI agent server (Python 3.12+, FastAPI, SQLite) with a Svelte web client and a separate Discord bot. [README.md](README.md) covers what it is, how to install it and how to run a throwaway dev server; [FEATURES.md](FEATURES.md) is the exact list of tools, routes, settings and limits; [docs/DECISIONS.md](docs/DECISIONS.md) records why things are built the way they are (read it before changing a behaviour it names) and [docs/NON-GOALS.md](docs/NON-GOALS.md) what is deliberately left out.

## This checkout is the development environment

This folder (`~/clara`) is the **development** copy of Clara: the git working tree, with its own settings, data and key. The Clara the owner uses every day is a **release** installed on the same machine; it is not in this folder.

| | Development (this folder) | Production (the installed release) |
|---|---|---|
| Code | this working tree, run with `uv run` | `/opt/clara/current` → `/opt/clara/releases/<tag>`, put there by `install.sh` from a signed release |
| Settings | `.env` here (gitignored) | `/etc/clara/clara.env` |
| Data | `.dev/data` | `/var/lib/clara` |
| Secret key | `.dev/key` | `/etc/clara/secret-key.cred` (a systemd credential) |
| Process | `uv run clara-server`, started by hand | `clara.service`, user `clara`, started at boot |
| Network | port 8800, `CLARA_TAILSCALE=off`, `CLARA_DISCORD_AUTOSTART=false` | port 8765, Tailscale on (Funnel only on port 8443 or 10000, and only when `CLARA_EVENTS=on`), the server starts the Discord bot |

- Work here. Do not edit anything in `/opt/clara`, `/var/lib/clara` or `/etc/clara`, and do not stop, restart or reconfigure `clara.service` unless the owner asks. The tests build their own temporary data.
- In the owner's shell `clara …` is an alias for **production** (top of [docs/OPERATIONS.md](docs/OPERATIONS.md)); `uv run clara …` in this folder is development.
- `.dev/data` started as a copy of the real data (connected accounts, conversations, memory): treat it as personal data. Never print it, commit it or send it anywhere. A dev server on that copy acts for real beside production: its reminders and schedules fire, its hooks and the mail, GitHub, school (Moodle, Auriga) and feeds polling read the real accounts and the sites you follow, and the vault is pushed to its remote. `CLARA_RUN=off` only switches sandbox scripts off; it prevents none of this. For anything that does not need the old data, start from an empty data folder (its own key, no accounts). On the copy, set `CLARA_MAIL_POLL_SECONDS=0`, `CLARA_GITHUB_POLL_SECONDS=0`, `CLARA_SCHOOL_POLL_SECONDS=0`, `CLARA_FEEDS_POLL_SECONDS=0` and `CLARA_VAULT_PUSH=false`, and pause its schedules and hooks first.
- Never open or print a key or token file (`.dev/key`, `.dev/discord/*`, anything with credentials under `/etc/clara`): names, sizes and paths only. Never ask for a secret to be pasted in the chat; secrets go through `clara secrets set` (a hidden prompt) and never into `.env`.
- **You may commit, tag and push** once a change is ready: run the checks first, and commit only what belongs to the task. Never commit or push `.env`, `.dev/`, keys, tokens or personal data. Merging, deleting branches and removing worktrees stay with the owner. Read-only git (`status`, `diff`, `log`, `show`) is fine.
- A release is a tag `vX.Y.Z` on `main`: the Release workflow builds it, signs it (the key is a secret of the GitHub repository) and publishes the sandbox image. `v1.10.0` is out. Push a release tag only when the owner asks for that release. Never push a test tag (`-rc…`) or make a test release on this repository: rehearsals use a throwaway repository.
- `../../clara-companion` (a separate private repository) holds the desktop and phone apps and has its own agent guidance file. Never push it anywhere public; Mochi, the sounds and the outfits in it are not MIT.
- Planned work is in [TODO.md](TODO.md).

## Branches

`main` is always releasable: a release is a tag on `main`, and CI runs on every pull request and on pushes to `main`. A feature gets one branch named `feat/<name>` and a fix that stands on its own gets `fix/<name>`, both started from an up-to-date `main`. A fix for work that is not merged yet goes on that feature's branch. Never name a branch `a` and another `a/b`: Git cannot hold both. Keep branches short: merge through a pull request once CI is green, then delete the branch. Documents may go straight to `main`, with no branch: `TODO.md`, `README.md`, `FEATURES.md`, `CHANGELOG.md`, `docs/` and any other Markdown document. Code, tests, scripts, configuration and `web/` still go through a branch. Tag only on `main`, after the merge and a green run. The owner creates, merges and deletes branches: check which branch is checked out before changing code, and if it is `main` for a feature or a fix, suggest the branch name instead of switching branches yourself.

## Several instances at once

Run parallel instances as git worktrees, not copies: from this checkout, `git worktree add ../worktrees/<name> -b feat/<name> main`. A worktree has every tracked file and nothing git ignores, so in each new one:

- `uv sync --all-extras` (its own `.venv`).
- A `.env` copied from here, with its own `CLARA_PORT`: two dev servers on one port collide. Do not copy `.dev/` (its key and the real data); start from an empty data folder, as above.
- `scripts/build-web.sh --quick` only if the instance touches `web/`.

Git refuses to check out one branch in two worktrees, so each instance has its own branch. Claim the item an instance works on in [TODO.md](TODO.md). Do not resume one session in two terminals: their messages interleave in one transcript. Use `/branch` or `--fork-session` instead. The owner merges, deletes the branch and removes the worktree with `git worktree remove`.

## Commands

```bash
uv sync --all-extras                                  # venv with dev tools and discord.py
uv run pytest -q                                      # whole suite (~25 s)
uv run pytest -q tests/test_gate.py                   # one file
uv run pytest -q tests/test_gate.py::test_name        # one test (-k "words" also works)
uv run ruff check src tests scripts                   # lint: exactly what CI runs
uv run mypy                                           # types of the packages listed in pyproject.toml: CI runs it
uv run clara-server --check                           # start-up checks only (settings, permissions, DB, key, default mode file), then exit
scripts/build-web.sh [--quick]                        # web/ -> src/clara/web/dist, in a pinned Node container (podman or docker)
scripts/build-release.sh v1.11.0                       # builds a release and checks it the way the updater does
CLARA_REQUIRE_SANDBOX=1 uv run pytest -q tests/test_workspace.py -k sees_no_network   # real rootless-Podman test; skipped without Podman
```

- On this machine the virtualenv is Python 3.14 and has no `pytest` launcher (`uv run pytest` fails with "Failed to spawn"): write `uv run python -m pytest -q …` instead, with the same arguments.
- CI runs lint, mypy and tests on Python 3.12 and 3.13, the web build, the Podman sandbox test and a release dry run.
- Ruff selects `E,F,I,B,UP,S,ASYNC,G,RUF100` at line length 120. `ASYNC` is on, so blocking calls (`subprocess.run`, `open`) inside an `async def` fail lint: put them in a sync helper. `RUF100` fails on a `noqa` for a rule that is not selected.
- `ruff format` has been applied to `src/` only; `tests/` keeps its original compact layout, so do not format whole test files.
- mypy is enforced only on the packages listed under `[tool.mypy]` in `pyproject.toml` (they have no error); add a package there, one line, once it has none. The whole of `src/clara` still has errors (143 on 2026-12-26). pip-audit, pytest-cov and vulture are dev dependencies but not enforced. Dead code: `uv run python -m vulture src/clara src/clara_discord --min-confidence 80` (through the module, not the `.venv/bin/vulture` launcher: a venv copied from another folder keeps launchers whose first line names that folder's Python; `uv sync --reinstall` rewrites them). Route handlers, overrides and the like are false positives (`docs/audits/2026-11-27/findings/duplicates.md`).
- `src/clara/web/dist/` is the gitignored build output of `web/` (shipped in the wheel and releases). The build and `svelte-check` run in the container script; no Node is assumed on the host.

## Architecture

**One `Services` object, built in two phases.** `app.build_services()` creates the core (db, secrets, tokens, events, memory, time, gate, providers, agent, a toolbox with the memory/time/knowledge tools) and `wire()` connects the parts that call each other. `app.extend()` then calls each optional subsystem's `install(s)` (workspace + sandbox, connectors, vault, packs, triggers, ops), which adds its tools to `s.toolbox` and sets its `Services` attribute, `None` when that part is off. Tests need both calls (see the `services` fixture in `tests/conftest.py`). The API layer (`api/*.py`), the agent and the tools only ever receive `Services`.

**Imports go one way, and a test says so** (`tests/test_imports.py`, DECISIONS.md « Import layers »): core (`db`, `timeutil`, `secrets`, `auth`, `events`, `runtime`, `settings`, small helpers) → `gate` and `tools` → `memory`, `llm`, `agent`, `knowledge`, `panel`, `timekeeping`, `skills`, `folders` → the optional parts (`connectors`, `automations`, `workspace`, `packs`, `mirror`, `dictation`) → `services`, `app`, `console`, `api`, `cli`, `ops`. A file imports only from its own layer or lower; a new package goes in the test's table. Tool modules live next to their domain (`memory/tools.py`); `tools/` holds only the base.

**Every capability is a `Tool`, and every tool call goes through the gate.** A `Tool` (`tools/base.py`) pairs a function with a `describe()` that returns an `Action` (tool, level, action class, `prefix:target` targets, summary) *before* anything runs. `Toolbox.call` asks `gate.decide(action, situation)`: floor (non-overridable) → local-only and chat-only limits → the verdict of the conversation's mode (`gate/modes.py`: approve, ask or refuse per tool, action class and target, the most specific line wins; a tainted turn gets the line's `(if tainted)` verdict; what a mode does not name takes the default mode's, a TOML file read at start) → the secret check, which can only make it stricter. The result is run, refused, or held as an approval request. A tool whose request must show what it found by fetching (`feed_follow`: the feed and its latest titles) has a `prepare`, which `Toolbox.call` awaits before `describe` (not async) and which must itself stay inside what the gate would allow. A new tool needs a sensible class/level/target, not just a function. Tool failures come back to the model as text, never as a crashed turn; tools not offered in a turn are not run whatever the model asks.

**Approvals have two possible executors; exactly one must run an approved action.** In a chat, the turn holds its requests from the moment they are created (`TurnState.waits_for_approvals`, `Approvals.hold`) so `decide()` hands the answer to the turn; with nobody holding it (unattended, client gone), `decide()` runs the action itself and a follow-up turn tells the model. `Approvals.release` runs from the turn's `finally`.

**`Agent.turn()` (`agent/turn.py`) is the single path for all conversation**, from any client and from the server's own unattended runs (reminders, tasks, automations, approval follow-ups). `Agent` is split by role into mixins: the prompt and its fit in `turn_prompt.py`, the model round and its tool calls in `turn_tools.py`, waits and approvals in `turn_waits.py`, compaction and titles in `compaction.py`, shared types in `turn_types.py`; import them from `agent/turn.py`. It yields event dicts; streaming clients forward them, `Agent.answer()` runs a turn to its end and returns the reply. Prompts are never silently truncated (summarise, then drop with a `warning` event, else `PromptTooLarge`). `mode="unattended"` turns never wait for approvals.

**Time-driven services share one loop shape** (`timekeeping/dueloop.py`): reminders, tasks, automations and booked calls each fire what is due, sleep until the next item, and catch their own errors; the systemd watchdog is fed only while every loop turns. `automations/` (one kind: a tree of AND and OR over events, instants and conditions of time) writes events, planned runs and the source cursor in one transaction so a crash neither loses nor repeats work.

**Persistence.** One SQLite connection (`db/connection.py`), shared by the event loop and worker threads behind a lock; call it directly from async code, and use `transaction()` (BEGIN IMMEDIATE) for writes that must stand together. Schema changes are append-only numbered files in `db/migrations/`, SQL or (when a conversion needs code) Python with `migrate(connection)`, in one sequence (`PRAGMA user_version`; a backup is taken first; each runs in one transaction; a DB newer than the code is refused). Three separate stores of configuration, never mixed: `settings.py` (env / `.env`, read once, strict, non-secret), `runtime.py` (live knobs in the `settings` table, changed from the console/Admin page; unknown keys refused), and `secrets/` (AES-GCM in the DB, key from a systemd credential).

**The workspace is a tree that sandboxed scripts write into, so the host treats it as untrusted.** `workspace/store.py` keeps it as a git repo with a commit per change; `workspace/paths.py` is the only door to files (no links, no `.git`, regular files only, reads capped at `CLARA_WORKSPACE_MAX_FILE`); every host git call passes `-c core.fsmonitor=false` and ignores submodules, and a commit first removes nested `.git` and gitlinks (`_untrack_repos`). `workspace/sandbox.py` runs scripts in rootless Podman with an empty environment and no fallback to a plain process. Apply the same suspicion to anything else that reads files or archives a script or an attacker could shape (`knowledge/ingest.py` counts real bytes, not zip headers).

**Processes.** systemd starts `clara-launcher` (`ops/launcher.py`), which runs the release the `current` link points to and handles updates and rollback through exit codes (75 = update ready, 76 = restart). `clara-server` binds 127.0.0.1 only (Tailscale serves it); with `CLARA_EVENTS=on` a second listener on 127.0.0.1 (`ops/door.py`, `api/door.py`) serves `POST /v1/events/<id>` and nothing else, and Funnel publishes only that one. The Discord bot (`src/clara_discord/`) is a separate process and an ordinary API client with its own token; the server can spawn it. Auth is enforced in `api/middleware.py` before routing, so a new `/v1` route is protected by default.

## Conventions that bite

- **FEATURES.md is tested against the code** (`tests/test_docs.py`). Adding a tool, route, `CLARA_*` setting, console command, secret, runtime knob, action class, event kind or alert without naming it in FEATURES.md (in backticks) fails the suite, and the tool count line (`N tools.`) must be updated.
- **Migration numbers are taken at merge, not when written.** Two branches that each add a `0025_*.sql` (or `.py`) merge without a git conflict, and Clara then refuses to start: `db/migrate.py` requires the numbers 1, 2, 3, … in order and checks them on import. Before writing one, list the highest number in every worktree (`ls src/clara/db/migrations/ ../worktrees/*/src/clara/db/migrations/ | grep '^0' | sort | tail -3`; a Python migration `NNNN_*.py` takes a number like a SQL one) and claim the next one in `TODO.md`. The branch that merges second renames its file after rebasing on `main`, checks that its SQL still fits the schema the other migration left, and runs the suite. Rename only a migration that never ran on a database you keep: a database records only its version, so a renamed migration runs again under its new number there, and the migration that now holds the old number is skipped. If it did run, restore that database from its `pre-migration-v<N>-…db` backup first. Never edit or rename a migration that is on `main`.
- Tests use `FakeLLM` (`tests/fakes.py`: scripted replies, `calls(("tool", {...}))` for tool calls) and `tests/mailworld.py` (a stand-in Gmail). The fixtures set `CLARA_RUN=off` and `CLARA_APPROVAL_WAIT=2`. `asyncio_mode = auto`; an unraisable exception (a leaked or un-awaited task) is configured to fail the test.
- Subprocesses are always argv lists, never a shell. A child that is awaited with a timeout must be stopped on timeout *and* on cancellation (see `ops/backups.py::_stop`).
- For test you can use ollama cloud model, and send mail to `jeanmichdu6934@gmail.com`, dedicated to tests.
- For any task, ask as many questions as you need, whenever you need, to uderstand precisely the user asking, before modify files.