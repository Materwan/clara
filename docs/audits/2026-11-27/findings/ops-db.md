# Database, ops, CLI, dictation, Discord bot, deploy, CI

Part: Clara server. Map of this slice: [codebase-map.md](../codebase-map.md).

## Findings

### OPS-1 [high] [bug] A Discord approval card longer than 2,000 characters raises and the approval never reaches Discord (and a Discord-started turn loses its reply)
- Where: `src/clara_discord/bot.py:759-772` (`show_approval`), callers `bot.py:637-638` (`ask`, inside the stream loop, only `except ClaraError` at `bot.py:651`) and `bot.py:804-805` (`deliver`, `kind == "approval"`, reached from `relay`, `bot.py:778-797`); the summary caps are in `src/clara/gate/approvals.py:59-66`.
- What: `show_approval` builds `text = f"🔐 Clara asks (#{id}, {level}): {summary}"` (+ `reason`) and calls `channel.send(text, view=...)` with no length handling and no `split_message`. The server stores summaries up to `mail_send: 8_000`, `automation: 24_000`, `deferred: 24_000` characters (`SUMMARY_FULL`), so any email draft over about 1,900 characters (or any automation prompt of that size) makes `channel.send` raise `discord.HTTPException` (400, content too long).
- Impact: (a) from the relay: the exception is caught by `relay`'s `except Exception` (log "event stream failed", reconnect with backoff); because the server acknowledges the event as soon as it writes it to the stream (`api/events.py:55-59`, still present from 2026-10-21 `api/events.py:57`) the approval event is never replayed, so a long mail approval is silently missing from #approval and only waits on the web site until it expires (24 h). (b) from `ask()` (a message typed in a Discord thread): the exception is not a `ClaraError`, so it aborts the `async for` and `ask()`: the answer of that turn is never posted in Discord (still present from 2026-10-21 `bot.py:319`, "ask() catches only ClaraError"; the new part is that a normal long email is a certain trigger).
- Fix: in `show_approval` cut the card to what fits (`text[:1900] + "…\nOpen the web site for the full text."` or `split_message` with the buttons on the last part) and catch `discord.HTTPException` in `ask()`/`deliver()` so one failed card cannot abort the stream; acknowledge the event cursor only after the client confirms (or let the bot `POST /v1/events/ack` after `deliver`).

### OPS-2 [medium] [bug] The restic retention (`forget --keep-daily/--keep-weekly --prune`) never removes anything: the remote repository grows for ever
- Where: `src/clara/ops/backups.py:213-232` (`remote()`): `backup --tag clara --host clara <path of clara-<stamp>.db> <workspace.bundle>` then `forget --tag clara --keep-daily N --keep-weekly M --prune`.
- What: restic's `forget` groups snapshots by `host,paths` by default. The database path contains the timestamp (`backups/daily/clara-20261127-033000.db`), so every nightly snapshot has a different path set and falls in a group of its own; each group keeps its one snapshot. Reproduced with restic 0.18.1 (the machine has it) in a throwaway local repository: three snapshots with distinct `clara-N.db` paths and `forget --tag clara --keep-daily 1 --keep-weekly 1 --dry-run` printed three groups, each "keep 1 snapshots", nothing to remove.
- Impact: the documented retention (14 daily, 8 weekly) is not applied remotely: every nightly database copy (including text the owner deleted, incognito conversations, purged data) stays on the other machine for ever, and the repository only grows (dedup limits the size, not the count). The `backup` alert never fires because nothing fails.
- Fix: add `--group-by host` (or `""`) to the `forget` call, or back up a fixed file name (copy the dated file to `backups/latest.db` first).

### OPS-3 [medium] [bug] One failing conversation stops the whole Discord mirror (cursor only advances after the whole pass; deleted message -> NotFound is never handled)
- Where: `src/clara_discord/mirror.py:122-137` (`run`: `except discord.HTTPException` logs, reports `error`, sleeps 5 s, retries), `mirror.py:139-161` (`sync_once`: `self.cursor = data["cursor"]` at line 161, only after every conversation), `mirror.py:356-376` (`write`: line 366 `await thread.get_partial_message(int(ids[index])).edit(content=part)`; also `thread.edit(name=...)` at line 272, none inside `suppress`).
- What: if a message the mirror wrote was deleted by hand in Discord and the stored text of that turn later changes (digest differs), `edit` raises `discord.NotFound`; `sync_once` aborts, the cursor stays, and the next pass (5 s later) asks for the same conversations again and fails on the same one. Same for any permanent refusal (`thread.edit(name=...)` with a title over 100 characters in the live path, a locked/archived thread, missing permission).
- Impact: mirroring of every conversation that sorts after the failing one stops permanently (until the message is restored or Clara restarted with a different state), the bot calls the Discord API and posts a `report(error=...)` every 5 s, and the Admin page shows a generic error.
- Fix: handle `NotFound` in `write` (post the part as a new message and report the new ids), and wrap each `await self.conversation(...)` in its own try/except so a failed conversation is reported and skipped while the cursor still advances (keep a per-conversation retry counter).

### OPS-4 [medium] [bug] Backups are taken on the live shared connection from a worker thread and from the event loop
- Where: `src/clara/ops/backups.py:117` (`asyncio.to_thread(self.local, ...)`) -> `backups.py:139` `backup_database(self.s.db.connection, ...)`; `src/clara/ops/updater.py:227` and `:317` (the same call made synchronously inside `async def _prepare` / `_preflight`); `src/clara/cli/ops.py:430`.
- What: `connection.backup()` runs on the same `sqlite3.Connection` the event loop uses, without taking `Database._lock`. SQLite's backup step holds the connection mutex for the whole copy (`pages=-1`), so the event loop blocks inside `db.execute` for as long as the copy takes (hundreds of MB of BLOBs: `conversation_files`, `skill_files`, `project_files`); in the updater it is the loop thread itself that copies. The copy also sees the connection's uncommitted pages, so a backup started between two statements of a `transaction()` running on the loop can capture a half-done transaction that is later rolled back.
- Impact: nightly stalls of the API (and a stall of `/update` preparation), and a rare backup (or pre-update/preflight copy that a rollback restores from) containing data that never committed.
- Fix: `backup_database(self.s.db.path, ...)` (the function already supports a path and opens its own read connection: a WAL snapshot that blocks neither side), and call it through `asyncio.to_thread` in the updater.

### OPS-5 [medium] [bug] `clara-discord.service` restarts for ever on exit codes the bot documents as "starting again will not help"
- Where: `deploy/clara-discord.service:19-20` (`Restart=always`, `RestartSec=10`, no `RestartPreventExitStatus`) versus `src/clara_discord/bot.py:42-43` and `bot.py:1297-1325` (exit 2: wrong setting, token, channel or intent; exit 3: another bot holds the state file); the autostart supervisor already honours them (`src/clara/ops/discord_bot.py:120-132`).
- What: with the unit, a wrong token/intent/channel id (exit 2) or a second bot (exit 3) loops every 10 s: a Discord login attempt per cycle, a log line, no alert (the "bot is gone" alert fires only after the server's heartbeat silence).
- Impact: repeated invalid logins against Discord's API (rate limit, possible temporary token/IP block), and a journal full of the same error; also `Restart=always` restarts after a clean exit 0.
- Fix: `Restart=on-failure` and `RestartPreventExitStatus=2 3`.

### OPS-6 [medium] [bug] `clara secrets rotate` runs while the server is up and can leave secrets under two different keys
- Where: `src/clara/cli/ops.py:133-140` (the `rotate` branch; compare `restore`, `migrate_command`, `purge`, which call `_stopped(settings)` at `cli/ops.py:71-77`), `src/clara/secrets/store.py:282-316` (`rotate` updates `self._key` only in the CLI process).
- What: the running server keeps the old key in memory; after the CLI commits the new key the server still encrypts new or refreshed secrets (OAuth refresh tokens, `store.set`) with the old key. Those rows can be decrypted by neither key, and there is no backup before the rotation.
- Impact: a connected account whose token was refreshed in the window needs to be reconnected; a secret set from the console is lost on restart.
- Fix: take `_stopped(settings)` (the instance lock) in the `rotate` branch and write a `manual` backup first.

### OPS-7 [medium] [security] `scripts/build-web.sh` runs `npm ci` (with lifecycle scripts, with network) in a container that has the whole checkout mounted read-write, including `.dev/` (real key and data) and `.env`
- Where: `scripts/build-web.sh:25-29` (`-v "$ROOT:/repo" ... sh -c "npm ci --no-audit --no-fund && npm run check && npm test && npm run build"`, `--userns=keep-id`).
- What: `$ROOT` is `main/`, which holds `.dev/key`, `.dev/data` and `.env`. `--userns=keep-id` gives the container the owner's uid, so 0600 files are readable. A compromised npm dependency (postinstall script, build plugin) can read and exfiltrate them over the container's default network, or modify tracked source.
- Impact: supply-chain compromise of the web toolchain reaches the real secrets and personal data of the development copy.
- Fix: mount only `web/` read-write plus `src/clara/web/dist` (or build to a temp dir and copy), use `npm ci --ignore-scripts`, and run `check/test/build` with `--network=none` after the install step.

### OPS-8 [medium] [security] Release workflow: third-party actions pinned by moving tag, signing secret in a job that has run unpinned actions, no check that the tag is on `main`
- Where: `.github/workflows/release.yml:25-37,47-58` (`actions/checkout@v5`, `docker/login-action@v3`, `docker/build-push-action@v6`, `astral-sh/setup-uv@v6`), `release.yml:60-66` (`CLARA_RELEASE_SIGNING_KEY` is the env of the build step), `release.yml:9-12` (`on: push: tags: ["v*.*.*"]`); also `.github/workflows/ci.yml` (same tag pins).
- What: actions are referenced by major tag, not by commit SHA. The job that receives the Ed25519 signing key and `contents: write` first ran `setup-uv`, `uv sync` and the test suite; a compromised action tag (or a dependency run by `uv sync`) can leave a modified `PATH`/`GITHUB_ENV`/shim that captures the key in the signing step. Any pushed tag `v*.*.*` (from any branch, by anyone with write access) makes a signed release; nothing checks the commit is on `main` with a green CI, although CLAUDE.md says tags are made on `main` only.
- Impact: the one key that authenticates updates (`CLARA_RELEASE_PUBKEY`) is exposed to every action in the job; a mistaken or malicious tag becomes a signed release that the owner's machine accepts.
- Fix: pin every action to a full SHA (Dependabot already updates `github-actions`), move signing to a separate job/environment with required reviewers that downloads the built artifact and only runs `release_signing.py`, and add `git merge-base --is-ancestor "$GITHUB_SHA" origin/main` as the first step.

### OPS-9 [medium] [bug] Launcher rollback paths: still present from 2026-10-21 (`launcher.py:126` and `launcher.py:134`)
- Where: `src/clara/ops/launcher.py:117-153` (the `while True` loop never tests `stopping` before `subprocess.Popen` at line 126; `restore(...)` at line 135 is not guarded).
- What: (1) SIGTERM during `healthy()` is forwarded to the new child only; after the rollback `continue` the loop starts the old release, which never receives the signal, and the launcher waits in `child.wait()` until systemd SIGKILLs it after `TimeoutStopSec=180`. (2) If `restore()` raises (disk full, locked file) after `switch(...)`, nothing is written to `run/update-result.json`, the launcher dies, and systemd restarts the old release against a database the new migrations already advanced (it then refuses with `SchemaTooNew`, a restart loop).
- Impact: a stop during an update takes three minutes and is a hard kill; a failed restore leaves the machine down with no explanation shown to the owner.
- Fix: `if stopping: return` at the top of the loop (and after `stop(child)`), wrap `restore` in try/except that writes a `rolled_back` result with the error.

### OPS-10 [medium] [bug] Event cursor is acknowledged before the bot has delivered the event (still present from 2026-10-21 `api/events.py:57`)
- Where: `src/clara/api/events.py:55-59` (`yield sse(item, event_id)` then `s.events.acknowledge(...)`), consumed by `src/clara_discord/bot.py:778-797` (`relay`: `failures = 0; await self.deliver(event)`).
- What: when `deliver()` fails (Discord 5xx, a 400 as in OPS-1, a rate limit exhausted) the exception restarts the stream, but the cursor already moved past the event. Reminders, alerts and approval cards are lost for Discord.
- Impact: missed reminders and alerts on Discord during any Discord outage; the "what was missed while the bot was away arrives when it reconnects" promise (bot.py docstring) only holds for an event that was never streamed.
- Fix: acknowledge on a client call (`POST /v1/events/ack`, which exists) made by the bot after `deliver()` succeeds, instead of at write time.

### OPS-11 [low] [perf] Updater does heavy synchronous work on the event loop
- Where: `src/clara/ops/updater.py:59-66` (`check_sums`: `(folder / name).read_bytes()` of an asset of up to `MAX_ASSET = 600_000_000` bytes, hashed in one go), called at `updater.py:199` inside `async def _prepare`; `updater.py:227` and `:317` (see OPS-4).
- What: reading and hashing the release tarball and copying the database run on the loop thread; `read_bytes` holds the whole archive in memory.
- Impact: the API freezes for seconds while an update is prepared; memory spike of the archive size.
- Fix: `await asyncio.to_thread(check_sums, ...)` with a streaming `hashlib.file_digest`.
- Also still present from 2026-10-21 `updater.py:186`: `runtime.set("sandbox_image", image)` is persisted (`updater.py:223`) before the backup, plan write and stop, so a later failure keeps the new pin (the rollback result restores it only if the launcher ran).

### OPS-12 [low] [bug] Backups of kinds `pre-update` and `pre-migration`, and `.partial` files, are never pruned; `clara purge` text overstates what it removes
- Where: `src/clara/ops/backups.py:150-153` and `backups.py:157-160` (`_keep` is applied to `daily`, `weekly`, `manual` only); `src/clara/ops/updater.py:227` (writes `pre-update/`), `src/clara/db/migrate.py:140` (writes `pre-migration-v<N>-<stamp>.db` in `backups/`), `migrate.py:84-100` (`backup_database` leaves the `.partial` file when `backup()` fails: still present from 2026-10-21 `migrate.py:66`); `src/clara/cli/ops.py:485-488` (`"deleted text is gone from the file"`).
- What: each update and each migration adds a full copy of the database for ever; stamped `.partial` leftovers from a failed copy (full disk) are not matched by `clara-*.db` retention and accumulate.
- Impact: disk growth on the one machine (the `disk` alert is the only guard), and all those copies, the 14 daily and 8 weekly copies and the remote copies keep text the owner deleted or purged: `purge` only vacuums the live file.
- Fix: prune `pre-update` (keep the last 3) and `pre-migration-*` (keep the last 3) in `_keep`, `unlink` the `.partial` in a `finally`/`except` in `backup_database`, and say in `purge`/OPERATIONS.md that backups are not purged.

### OPS-13 [low] [perf] Missing indexes on columns the code filters on (full table scans)
- Where / what (verified by running the migrations and reading the queries):
  - `conversations.mirror_rev`: `src/clara/mirror/service.py:274` `self._conversations("c.mirror_rev > ?", (since,))` runs on every bot poll (`SYNC_EVERY = 5 s`, `src/clara_discord/mirror.py:26`), `SELECT c.*` (with `summary`) over the whole table. No index in 0013.
  - `discord_threads.thread_id`: `src/clara/mirror/service.py:466, 471, 489` `WHERE thread_id = ?` (primary key is `conversation_id`).
  - `conversations.incognito`: `src/clara/memory/conversations.py:436-437` every 10 minutes (`incognito = 1 AND updated_at <= ?`).
  - Foreign-key child columns without an index, scanned on each parent delete (incognito/retention sweeps delete many conversations): `facts.conversation_id`, `reminders.conversation_id`, `tasks.conversation_id`, `dictation_clients.conversation_id`, `automations.project_id`, `facts.superseded_by`, `skill_projects.project_id`.
  - `ws_runs`, `usage_log.conversation_id`, `audit_log.conversation_id` are only read rarely (`packs/history.py`), so I left them.
- Impact: small today (a few thousand rows), but the first one is a periodic scan of wide rows every 5 s for the life of the install.
- Fix: one migration with `CREATE INDEX conversations_mirror_rev ON conversations (mirror_rev)`, `discord_threads_thread ON discord_threads (thread_id)`, `facts_conversation ON facts (conversation_id)`, `reminders_conversation`, `tasks_conversation`, and a partial `conversations_incognito ON conversations (updated_at) WHERE incognito = 1`.

### OPS-14 [low] [bug] Discord bot state file is written non-atomically; the SIGTERM close task is unreferenced (both still present from 2026-10-21)
- Where: `src/clara_discord/bot.py:250-252` (`_save`: `write_text` truncates then writes, and `_state()` returns `{}` on any read/parse error at `bot.py:243-248`); `bot.py:395` (`lambda: asyncio.ensure_future(self.close())`).
- What: a crash or kill during `write_text` leaves an empty/partial file; the next `_save` then writes only its own change, wiping the current conversation, the run-thread map and the remembered alert messages. The SIGTERM task is not kept, so it can be garbage collected mid-shutdown.
- Impact: lost thread map (run threads become unanswerable), alert messages never deleted from #alerts.
- Fix: write to `state.json.tmp` and `os.replace`; keep the task in `self._tasks`.

### OPS-15 [low] [duplicate] Same code or constants in two places that must agree
- `split_message` `src/clara_discord/bot.py:161-172` and `split` `src/clara_discord/mirror.py:48-59` (same algorithm; only the empty-text fallback differs), plus `LIMIT = 2000` at `bot.py:74` and `mirror.py:27`.
- `RETRY = (2, 5, 15, 30, 60)` and the exit codes `EXIT_SETTINGS = 2`, `EXIT_RUNNING = 3`: `src/clara_discord/bot.py:88-90` and `src/clara/ops/discord_bot.py:33-38`. The supervisor and the bot must agree on the meaning of exit codes; a change on one side silently breaks the other.
- The dictation defaults `VOICE_BYTES, VOICE_SECONDS = 30_000_000, 300` (`bot.py:78-81`) repeat the runtime knobs' defaults (`src/clara/runtime.py:213-222`).
- `backup_database(path, ...)` behaviour is re-implemented in `restore()` of `src/clara/ops/launcher.py:73-82`, and `schema_of` (`launcher.py:85-90`) duplicates `db.migrate.schema_version`.
- "Write a 0600 file" exists three times: `ops/private.py:50-54` (`write_private_text`), `cli/common.py:51-55` (`save_token`), `ops/traffic.py:33-34` (`_private`).
- `knowledge/projects.py:207-208` keeps `self._db = db.connection` and `self._lock = db._lock` and re-implements the `Database` helpers instead of using `db.all/one/execute`.
- Fix: share one splitter and one exit-code module (e.g. `clara_discord/exitcodes.py` imported by `ops/discord_bot.py`), use `db.migrate.schema_version`/`backup_database` in the launcher.

### OPS-16 [low] [bug] A French message in the bot (project language rule is English)
- Where: `src/clara_discord/bot.py:952`: `"↩️ Réponds ici : cette conversation est maintenant la conversation courante."`
- Impact: user-visible text breaks the "everything written into files is English" rule of `CLAUDE.md`.
- Fix: translate it ("Answer here: this conversation is now the current one.").

### OPS-17 [low] [dead] Legacy tables kept for ever and never read
- Where: `src/clara/db/migrations/0032_automations.py` creates `legacy_schedules`, `legacy_schedule_runs`, `legacy_triggers`, `legacy_trigger_runs` and `legacy_ids` ("A later migration may drop them"); `grep` finds no reader in `src/` (only `gate/legacy.py` reads `legacy_auto_levels/tool_levels/rules/settings`, created by 0031).
- Impact: old prompts, documents and filters stay in every backup for ever; `legacy_ids` has no consumer.
- Fix: a migration `0042` dropping the five unread tables after one release (and the three `legacy_*` of 0031 once `clara mode import-legacy` has been run or dropped).

### OPS-18 [low] [bug] The live answer edit can exceed 2,000 characters and freeze
- Where: `src/clara_discord/mirror.py:72-75` (`Stream.shown`: summary + `"\n"` + the last `SHOWN = 1900` characters) and `mirror.py:484-488` (`show` suppresses `discord.HTTPException`); `src/clara/mirror/text.py:78-91` (`tools_line` can reach about 120 characters).
- What: when the tools line is longer than about 100 characters the edit is refused (400) and silently ignored for the rest of the answer.
- Impact: the live view stops updating until the final edit.
- Fix: cut the tail to `2000 - len(summary) - 1`.

### OPS-19 [low] [security] `install.sh` details
- Where: `deploy/install.sh:30-31` (`usermod --add-subuids 200000-265535 --add-subgids ...` only when `clara` has no entry, no overlap check with existing users' ranges: Debian/Ubuntu give the second human user 165536-231071, which overlaps), `deploy/install.sh:46-47` (the tarball is extracted by `tar -xzf -` without checking `SHA256SUMS` or the signature, unlike the updater), `deploy/install.sh:61` (root runs `/opt/clara/current/.venv/bin/clara secrets new-key`, a file in a tree owned by the `clara` user: fine at first install, but a re-run after a compromise of that user runs its code as root).
- Impact: overlapping subuid ranges let two users' rootless containers own each other's files; first install trusts the tarball as given.
- Fix: choose the range with `awk` from the highest end in `/etc/subuid`; verify the tarball sum/signature when `SHA256SUMS` sits next to it; run `new-key` with `sudo -u clara`.

### OPS-20 [low] [security] Systemd hardening gaps
- Where: `deploy/clara-discord.service:19-39` (no `CapabilityBoundingSet=`, `RestrictSUIDSGID=`, `ProtectProc=invisible`, `ProcSubset=pid`, `SystemCallFilter=@system-service`, `ProtectClock`, `ProtectHostname`; `CLARA_URL=http://127.0.0.1:8765` is hard-coded while the port is a setting), `deploy/clara.service:30-38` (`ProtectSystem=full` makes `/usr /boot /etc` read-only only, so `ReadWritePaths=` adds nothing; no `ProtectKernelTunables`, `ProtectClock`, `ProtectHostname`, `RestrictSUIDSGID`, `SystemCallArchitectures=native`, `RestrictAddressFamilies`). `NoNewPrivileges`, `ProtectHome`, `ProtectKernelLogs`, `PrivateTmp` are left out on purpose and documented.
- Impact: defence in depth only; the bot talks to Discord and loopback, so it can have a tight set.
- Fix: add the options above to the bot's unit (it already runs on Python only) and test the server's unit option by option with Podman.

### OPS-21 [low] [security] The bot child inherits `CREDENTIALS_DIRECTORY`, the folder that holds the secrets store key
- Where: `src/clara/ops/discord_bot.py:44-55` (`env = {key: value ... if not key.startswith("CLARA_")}`) versus its docstring ("No other CLARA_* setting reaches it, so it never sees the secrets store's key"); `src/clara_discord/settings.py:41-47` reads `CREDENTIALS_DIRECTORY`.
- What: `CREDENTIALS_DIRECTORY` (systemd's folder with `clara-secret-key`) is not a `CLARA_` variable, so it is passed on; the bot (same uid) is told exactly where the key file is. The `CLARA_SECRET_KEY` variable is correctly stripped.
- Impact: weak: same user could find the file anyway, but the stated isolation is not what the code does.
- Fix: drop `CREDENTIALS_DIRECTORY` (and `NOTIFY_SOCKET`, `WATCHDOG_USEC`, `INVOCATION_ID`, `JOURNAL_STREAM`) from the child's environment.

### OPS-22 [low] [bug] `clara restore` details
- Where: `src/clara/cli/ops.py:454` (fixed `before-restore.db`, still present from 2026-10-21: a second restore overwrites the first safety copy), `src/clara/cli/ops.py:457` -> `src/clara/db/migrate.py:90` (`backup_database(source Path)` opens the backup through `connect()`, which runs `PRAGMA journal_mode = WAL`, so the backup file being restored is modified (WAL header, `-wal`/`-shm` side files) and the call fails on a read-only medium).
- Fix: a stamped name for the safety copy; open the source with `file:...?mode=ro` (as `launcher.restore` does) instead of `connect()`.

### OPS-23 [low] [bug] Smaller error-path gaps
- `src/clara/cli/common.py:78-85,95-110`: only `httpx.ConnectError` is turned into `ClientError`; a `ReadTimeout`, `RemoteProtocolError`, a non-JSON 200 (`response.json()`) or a bad `data:` line (`json.loads(line[6:])`) show a traceback in `clara-chat`/`clara-admin`. The bot's `src/clara_discord/api.py:30-38,59-65` has the same bare `response.json()` / `json.loads`.
- `src/clara/dictation/__init__.py:150-153`: `contextlib.suppress(BaseException)` around `await task` also swallows a cancellation of the request itself.
- `src/clara/ops/tailscale.py:57-65` (`run`): on cancellation (not timeout) the child process is left running.
- `src/clara/ops/backups.py:101-107` `_next_time`: `datetime.now(tz)` subtractions are naive wall clock (still present from 2026-10-21 `backups.py:94`).
- `src/clara/ops/discord_report.py:46-52` and `src/clara/api/events.py:93`: deque check-then-`popleft` from threadpool requests (still present).

## Unconfirmed

- `Database.transaction()` (`src/clara/db/connection.py:62-66`): if `COMMIT` itself raises (disk full, I/O error) the transaction may stay open while `_depth` is already 0; every later `BEGIN IMMEDIATE` would then fail with "cannot start a transaction within a transaction" until restart. SQLite sometimes rolls back by itself on I/O errors; confirm by forcing a `SQLITE_FULL` on commit (tiny `max_page_count`) and checking `connection.in_transaction`. A `try: COMMIT except: ROLLBACK; raise` would remove the doubt.
- Mirror live feed back-pressure: `Mirror.start/finish` take `self.lock` (`mirror.py:422`, `:490`) which `sync_once` holds across all Discord calls of a pass (`mirror.py:150-161`); during a first big sync the `live()` loop (`mirror.py:381-396`) is stuck in `on_live` and does not drain `/v1/discord/live`. Confirm by watching the server's live queue size during a sync of hundreds of conversations.
- Live `start` event carries the raw conversation title (`src/clara/mirror/service.py:74` `title_of`) while the sync clips it to 100 characters (`service.py:303`); a longer title makes `forum.create_thread(name=...)` raise (`mirror.py:300-302`). Confirm the maximum length the conversation API allows for a title.
- `finish_stream` (`mirror.py:493-520`): if the first edit is suppressed and a later `thread.send(part)` raises, `report(posts=...)` is not sent and the next sync (posted = none) writes the whole answer again as new messages (duplicates). Confirm with a forced 400 on a second part.
- Rollback `restore()` after a new release has already written for 60 s loses that data by design (`launcher.py:133-136`); not a defect, noted for the owner.
- Whether Podman rootless survives `ProtectKernelTunables=true`, `ProtectClock=true`, `RestrictSUIDSGID=true` and a `CapabilityBoundingSet` on `clara.service`: needs a real Podman test, which I did not run.

## Not covered

- Did not read `src/clara/cli/chat.py` (820 lines) beyond its header and the shared `cli/common.py`; `cli/admin.py` and `ops/usage.py`, `ops/status.py` (after the first 60 lines), `ops/tailscale.py` after line 140, `ops/traffic.py` retention beyond what is quoted were skimmed only.
- Did not run the test suite, the web build, the release script, `install.sh` or any systemd unit (no root, no services); the migrations were run only on a throwaway database in the scratchpad (since deleted), never on `.dev`.
- Server-side Discord pieces (`src/clara/mirror/*`, `src/clara/events/delivery.py`, `api/discord*.py`) belong to other slices; I read them only where the bot's behaviour depends on them.
- Real-Discord behaviour (rate limits, forum limits, archived-thread edit rules) was not exercised; all Discord findings come from reading the bot and discord.py usage.
- `docs/audits/audit-2026-10-21.md` items for these files that are fixed (for example the `CLARA_SECRET_KEY` command-line exposure in `install.sh`, now passed through the environment) are not repeated.
