# Audit — 2026-11-27

Full review of Clara and of the island (`~/coucou_copy`: Tauri desktop app, Claude Code relay, Android app) for bugs, security weaknesses, performance problems, duplicate logic and dead code, with a map of the code.

## Summary

- **Audited:** Clara `main` at `e4918e4` (v1.8.1, clean tree) and the island at `d541654` (clean tree).
- **How:** thirteen reviewers (Sonnet), one per slice, plus one static-check run (Haiku). Each finding quotes `file:line`. Line numbers come from the reviewers and were spot-checked, not all re-read.
- **Rules:** nothing in either repository was changed. No server, model, Discord, Podman, Gradle or cargo was run. Reviewers reproduced some findings in throwaway scratch folders.
- **Findings:** 286 in total (critical 1 · high 12 · medium 84 · low 189), counted before merging overlaps (see [Overlaps](#overlaps)).
- **Added 2026-11-28:** 4 findings (INC-1 to INC-4, medium 2 · low 2) from the analysis of a production incident, in [findings/incident-subagents.md](findings/incident-subagents.md). They are in the index below, not in the 286.
- **Added 2026-11-28:** a review of the code's structure (what is good, what needs improvement, what is bad, and the changes grouped by size) in [structure-review.md](structure-review.md).
- **Still present from 2026-10-21:** 45 findings are marked "still present" in their title. The rest of that audit's items in these slices were found fixed.
- **Contents of this folder:**

  | File | What it holds |
  |---|---|
  | `README.md` | this summary, then the index of every finding |
  | [codebase-map.md](codebase-map.md) | the map of the code |
  | `findings/*.md` | one report per slice, with evidence, impact and the smallest fix for each finding, plus what the reviewer could not confirm or did not cover |
  | [static-checks.md](static-checks.md) | ruff, vulture, mypy, pytest, tsc, npm audit |
  | [structure-review.md](structure-review.md) | the structure of the code: what is good, what needs improvement, what is bad, the changes by size |

### Checked by hand

I re-read or reproduced these myself:

| ID | Check |
|---|---|
| **SEC-1** | Reproduced with git 2.53 and the workspace's flags and environment. A nested repo's `filter.x.clean` ran on the host during the outer `git status --porcelain`. With `-c diff.ignoreSubmodules=all` it did not. `deploy/default-mode.toml:42-44` approves the `run` class with no card. |
| **API-1** | `api/admin.py:49-67`: `create_token` and `change_token` have no scope check, against THREAT-MODEL ("scripts may answer none", "the Discord bot and scripts cannot"). |
| **CON-1** | `decode_header_value("=?utf-8?b?a?=")` raises `email.errors.HeaderParseError`, which is not caught at `connectors/mail.py:222`. |
| **OPS-1** | `clara_discord/bot.py:759-773` sends the whole summary in one message, with no 2,000-character cut. |
| **PAK-2** | `knowledge/vault/tools.py:242-256` (`vault_edit`) has no `secret_kinds`; the other three vault writers (lines 81, 138, 157) do. |
| **ITS-2 / CTR-1** | The server accepts `allow_once`, `refuse_once`, `allow_conversation` (`gate/approvals.py:49`). The island sends `allow_always` (`clara-map.ts:176`, `link.rs:44`). |

## Fix first

In this order. Each is small, and the finding names the fix.

1. **SEC-1 (critical, sandbox escape)**
   - **Smallest fix:** add `-c diff.ignoreSubmodules=all` to `Workspace._argv` (`workspace/store.py:98`).
   - **Better:** also remove every nested `.git` before `add -A`.
   - **Test:** a filter-driver test beside the fsmonitor one.
   - **Why first:** reachable from a tainted turn with no card, and it runs as `clara`, with access to the database and backups.
2. **API-1 (high): any token can make itself `all`.**
   - **Fix:** `settled_by_you` on every admin write and in the console's `/tokens`, `/secrets`, `/stop`, `/restart`, `/update`.
   - **Why it matters:** until this is fixed, a leaked island, phone or Discord token is a full-access token.
3. **What the approval card shows is not what runs.** One theme across four clients:
   - SEC-2 / WEB-1: a networked `ws_run` shows its first line, cut at 120 characters.
   - SEC-11: other outbound classes don't show their content.
   - ITS-1: the island shows about 70 characters.
   - ITS-5: island MCP tools show only the tool name.
   - OPS-1: Discord crashes on more than 2,000 characters.
   - WEB-2: the reason sits under a 24,000-character summary.
   - **Fix:** make the server summary complete (`SUMMARY_FULL` for `run_network` and the other outbound classes). Then every client follows the Android rule: a summary it cannot show whole disables Allow and points to the site (AND: `ClaraMap.request` cuts at 500 and fails closed).
4. **Model-supplied regex on the event loop.** SEC-3 (`ws_search`) and DUP-1 / PAK-7 (`search_project`) both freeze the whole server on `(a+)+$`. RE2 is already a dependency (`automations/matching.py`): use it in both.
5. **CON-1:** catch `email.errors.HeaderParseError` (or `Exception`) in `decode_header_value`. Skip one unparsable message in `Gmail.summaries` instead of failing the batch.
6. **PAK-2 and PAK-1:**
   - PAK-2: run the secret scan in `vault_edit`.
   - PAK-1: `--literal-pathspecs` plus the marks and regular-file check in `read_created_file`'s diff mode.
7. **ITS-2 / CTR-1:** remove "Always" from the island (TS, Rust, test).
8. **API-2:** decide on the token's kind, not the `X-Clara-Client` header.
   - **Read CTR's note first:** the island and phone send `?client=island|phone` to `/v1/dictation`. Validate it against the token, don't drop it.
9. **The taint leaks** (theme 2 below), starting with AUT-2, AGT-2 / SEC-8 and AGT-3.

## Themes

1. **Approval cards** (see Fix first, item 3).
2. **Outside text reaching a clean turn, or taint being lost.**
   - Taint lost: AUT-2 (closing turn of a waiting run), AUT-3 (stranger's subject as the conversation title), AGT-3 (compaction purges the tainting rows), CON-4 (failed calls don't taint).
   - Outside text around the quarantined reader: CON-3 (URLs and address fields), SEC-4 (provenance marks miss ignored files, nested repos and copies), SEC-9 (networked script stdout), PAK-1 (raw diffs of quarantined files).
   - Facts changed by a tainted turn: AGT-2 / SEC-8.
   - Local-only text sent out: SEC-6 (`notify`, `remind`, `add_task` → Discord), SEC-7 (`search_history`), PAK-10 (`day_activity`).
3. **Authority comes from the wrong place.**
   - API-1 (no scope on admin writes), API-2 (header label instead of token kind), API-3 (open streams survive a revoke or a logout), WEB-12 (sign-out leaves the stream).
   - On the island: RST-3 (`link_test` sends the stored token to any URL) and RST-4 (every command open to every window).
4. **Work on the event loop.** These freeze every request, stream and due-loop:
   - Regex: SEC-3, DUP-1, PAK-4, CON-14.
   - Attachment and HTML parsing: API-4, PAK-9, CON-5.
   - Vault walks and indexing: PAK-5, PAK-6.
   - Day reading: PAK-11.
   - Workspace size walk: SEC-14.
5. **Lost on failure: publish and commit in the wrong order.**
   - AUT-5 (reminders and tasks), CON-13 (mail notifications).
   - OPS-10 / CTR-4 (the event cursor is acknowledged before delivery, and the island and phone never resume with `after`).
   - OPS-3 (one bad conversation stops the Discord mirror).
6. **Twin tables that drift.**
   - **Proof that it happens:** ITS-2 (island `ANSWERS` vs server).
   - DUP-13: mirror `LABELS` lacks 44 tools and web `NOTES` lacks 16.
   - Settings declared twice: ITS-10, CTR.
   - The TS vs Kotlin event mapping: CTR-5, AND-16.
   - DUP-2 (two JSON-object parsers; the weaker one drops answers), DUP-3 (25 one-line cleaners with two invisible-character tables), DUP-4 (four path normalisers), DUP-6 (three GitHub clients).
   - **Pattern to copy:** the shortcut and `sendsTokenInClear` twins already have a test that keeps them in step. The others need one too, or a single source.
7. **Operations.**
   - OPS-2: restic retention never deletes anything, because every snapshot's path contains a timestamp, so the remote grows for ever.
   - OPS-5: `clara-discord.service` loops on a bad token.
   - OPS-6: `secrets rotate` runs with the server up.
   - OPS-7: `build-web.sh` runs `npm ci` with `.dev/` mounted.
   - OPS-8: release actions are pinned by tag.

## Production incident: slow sub agents (added 2026-11-28)

On 2026-11-27, in conversation `c067ae2d0f818765c` (production, v1.8.1), sub agents switched to the fallback model and were slow. Full analysis, with the data and the method: [findings/incident-subagents.md](findings/incident-subagents.md).

- **The switch was a rate limit.** OpenCode Go refused 61 calls with HTTP 429 `rate_limit_error`, in three bursts. Each burst came when a batch of sub agents started.
  - The fallback is on the same account, so it was refused too, and two sub agents failed (INC-2).
  - Nothing paces the retries after a 429 (INC-3).
- **The slowness was Clara's own queue, not the model or the tools.**
  - The model ran at 62 to 97 tokens/s all day, and tools without a reader call took about 0 s.
  - Sub agents, follow-ups and the quarantined reader share the 5 background slots. Reader calls spent 62% of their time waiting for one, which made a tool step with a reader call take a median of 48 s (INC-1).
- **Why it looked like a slow model.** The recorded duration of a model call includes the wait for a slot, and the answer budget is charged for that wait (INC-4).

## Overlaps

Some reviewers reported the same defect from their own side. The counts above include both copies.

| Same defect | Note |
|---|---|
| SEC-2 = WEB-1 | |
| ITS-2 = CTR-1 | |
| AGT-2 ≈ SEC-8 | |
| SEC-3 + DUP-1 ⊇ PAK-7 | `search_project` is the copy SEC-3 does not cover |
| API-4 ≈ PAK-9 ≈ part of CON-5 | |
| API "event cursor" (still present) = OPS-10 ≈ CTR-4 | CTR-4 is the client side |
| AUT-11 ≈ OPS-17 | unread `legacy_*` tables |
| AUT-16 ⊂ DUP-13 | |
| `GET /%00` 500: WEB-21 = an API still-present item | |

## Coverage

- **Not run:** the pytest result is in [static-checks.md](static-checks.md). Nothing ran on Windows or Android, there was no cargo or Gradle, and no live Google, GitHub, Moodle, Auriga, Discord or model was called. Findings about real-service behaviour are marked unconfirmed in their report.
- **Not reviewed:** `src/mochi/` and `public/sounds` in the island (third-party artwork). Large CSS files were only grepped.
- **Partly read:** `cli/chat.py` and `cli/admin.py`, `ops/tailscale.py` past line 140, `ops/status.py`, `ops/usage.py`.
- **Interrupted:** two usage-limit stops and one `/tmp` quota stop hit during the run. Every reviewer resumed and finished. The Android reviewer could not finish its dead-code greps.

## Index of all findings

Sorted by severity, then by ID. The kind is as the reviewer labelled it.

| ID | Severity | Kind | Finding | Report |
|---|---|---|---|---|
| SEC-1 | critical | security | C1 is only partly fixed: a nested repo's `filter.<name>.clean` still runs on the host in `git status` (still present from 2026-10-21 C1, store.py:134) | [security-core.md](findings/security-core.md) |
| API-1 | high | security | Token, secret, settings, stop/update and console routes have no scope check: any token can make itself `all` | [api.md](findings/api.md) |
| CON-1 | high | bug | A malformed encoded-word in one mail header makes the mail poller fail forever, and breaks `mail_search` and `mail_read` | [connectors.md](findings/connectors.md) |
| CTR-1 | high | bug | The island's "Always" button sends `allow_always`, which the server has refused since modes replaced rules (422 every time) | [contract.md](findings/contract.md) |
| DUP-1 | high | duplicate/security | The model's regex is compiled with Python `re` in two places; only one is SEC-3, and RE2 is already a dependency | [duplicates.md](findings/duplicates.md) |
| ITS-1 | high | security | Approval card shows ~70 characters on one line; the dangerous part of a long summary is hidden and cannot be expanded | [island-ts.md](findings/island-ts.md) |
| ITS-2 | high | bug | "Always" on every Clara card sends an answer the server no longer accepts | [island-ts.md](findings/island-ts.md) |
| OPS-1 | high | bug | A Discord approval card longer than 2,000 characters raises and the approval never reaches Discord (and a Discord-started turn loses its reply) | [ops-db.md](findings/ops-db.md) |
| PAK-1 | high | security | `read_created_file` diff mode bypasses the workspace quarantine marks, the vault's hidden-folder rule and pathspec literalness | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-2 | high | security | `vault_edit` skips the secret scan that the other vault writers run | [packs-knowledge.md](findings/packs-knowledge.md) |
| SEC-2 | high | security | The approval card of a networked script shows only the first line of the command, cut at 120 characters | [security-core.md](findings/security-core.md) |
| SEC-3 | high | security/bug | `ws_search` with `regex=true` can freeze the whole server (ReDoS on the event loop) (still present from 2026-10-21 store.py:233) | [security-core.md](findings/security-core.md) |
| WEB-1 | high | security | The approval card for `ws_run` shows only the first line (<=120 chars) of the command; the rest of a script is invisible | [web.md](findings/web.md) |
| AGT-1 | medium | bug | A stopped turn records the calls that already ran as "[not run: the answer was interrupted]" | [agent.md](findings/agent.md) |
| AGT-2 | medium | security | The global memory lacks every guard of the scoped memory: a tainted turn can hide or delete a confirmed fact, and can fill the memory with unconfirmed ones | [agent.md](findings/agent.md) |
| AGT-3 | medium | security | With `CLARA_PURGE_SUMMARISED=true`, compaction deletes the tool rows that carry the conversation's taint | [agent.md](findings/agent.md) |
| AGT-4 | medium | bug | A cut or aborted model stream is stored as a complete answer, and broken tool-call JSON becomes `{}` and still runs (still present from 2026-10-21 openai.py:79 and openai.py:241) | [agent.md](findings/agent.md) |
| AGT-5 | medium | bug | The post-answer compaction runs outside the conversation lock, and the prompt is built from a conversation row read before the lock (still present from 2026-10-21 turn.py:593) | [agent.md](findings/agent.md) |
| AND-1 | medium | perf | Keystore decryption on the main thread for every `isPaired` / `hasClara` / `hasComputer` read | [island-android.md](findings/island-android.md) |
| AND-2 | medium | bug | "Share to Coucou" on a freshly started process says "not paired" | [island-android.md](findings/island-android.md) |
| AND-3 | medium | security | FLAG_SECURE does not cover the diff sheet, the session screen, history or the Home panels | [island-android.md](findings/island-android.md) |
| API-2 | medium | security | Authorization decisions use the client-supplied `X-Clara-Client` label instead of the token's own kind | [api.md](findings/api.md) |
| API-3 | medium | security | Open SSE streams keep running after the token is revoked or the web session ends | [api.md](findings/api.md) |
| API-4 | medium | perf | Attachment decoding and PDF/Word/Pillow work runs on the event loop (still present from 2026-10-21, api/chat.py:78) | [api.md](findings/api.md) |
| AUT-1 | medium | bug | A cron or date that falls in the spring-forward gap is silently never run | [automations.md](findings/automations.md) |
| AUT-2 | medium | security | The closing turn of a waiting run loses the run's taint and tool allow-list | [automations.md](findings/automations.md) |
| AUT-3 | medium | security | Text a stranger wrote outlives the run: it becomes the conversation title and stays readable by tools that do not taint | [automations.md](findings/automations.md) |
| AUT-5 | medium | bug | Reminder and task notification published after the state is committed: a failing `publish` loses it (still present from 2026-10-21 `reminders.py:165` and `tasks.py:651`) | [automations.md](findings/automations.md) |
| AUT-6 | medium | bug | Task positions: the first sibling gets 0 and every later sibling gets 0 too (still present from 2026-10-21 `tasks.py:429`) | [automations.md](findings/automations.md) |
| CON-2 | medium | security | `mail_event` reads the sender with a naive regex, so the sender address of a hook event can be forged and `self_caused` can be set by a stranger | [connectors.md](findings/connectors.md) |
| CON-3 | medium | security | Free text reaches the conversation through URLs and "code-made" address fields, around the quarantined reader | [connectors.md](findings/connectors.md) |
| CON-4 | medium | security | A failed tool call returns outside-controlled text and does not taint the turn | [connectors.md](findings/connectors.md) |
| CON-5 | medium | perf | HTML and PDF/Word parsing runs on the event loop in four places (and a 25 MB mail blocks it for about 9 s) | [connectors.md](findings/connectors.md) |
| CON-6 | medium | bug | The two HTML-to-text converters drop the whole body when `</head>` is missing, and the mail one when it meets `<embed>` | [connectors.md](findings/connectors.md) |
| CON-7 | medium | bug | `resolve_public` returns one address (the lexicographically first), with no fallback | [connectors.md](findings/connectors.md) |
| CON-8 | medium | bug | Still present from 2026-10-21 (`web.py:208`): a page over the limit is cut with no note, and the charset comes from the header only | [connectors.md](findings/connectors.md) |
| CON-10 | medium | bug | Still present from 2026-10-21 (`drive.py:241`): `Drive.update` uploads every file as `text/plain` | [connectors.md](findings/connectors.md) |
| CON-11 | medium | bug | Still present from 2026-10-21 (`github.py:205`, `connectors/tools.py:151,248,259`): GitHub append corrupts non-UTF-8 files; `str(content)` writes a dict argument as a Python repr | [connectors.md](findings/connectors.md) |
| CON-12 | medium | bug | Still present from 2026-10-21 (`gmail.py:254`): an attachment response without `data` is saved as a successful empty file | [connectors.md](findings/connectors.md) |
| CON-13 | medium | bug | Still present from 2026-10-21 (`mail_watch.py:123`): mail notifications are published before the cursor moves | [connectors.md](findings/connectors.md) |
| CON-14 | medium | perf | Moodle's cleaner has a quadratic regex; the "cut keeps hostile runs cheap" claim does not hold for it | [connectors.md](findings/connectors.md) |
| CTR-2 | medium | bug | Android turns any 429 / 503 / 422 / 409 of a dictation or chat into one fixed meaning; the island reads the server's `error.code` | [contract.md](findings/contract.md) |
| CTR-3 | medium | bug | The Android desktop-link features that need a counterpart the Rust server does not have (mDNS discovery, relay, chat, recap, services), and the doc says it has them | [contract.md](findings/contract.md) |
| CTR-4 | medium | bug | Events can be lost between the server's write and the client's read, and neither the island nor the phone has a way to notice | [contract.md](findings/contract.md) |
| DUP-2 | medium | duplicate/bug | Two "first JSON object in a model's answer" parsers; the weaker one loses the answer when the model adds a brace after it | [duplicates.md](findings/duplicates.md) |
| DUP-3 | medium | duplicate | "One safe line of someone else's text, cut" exists in 25 copies, with two different invisible-character tables and four truncation conventions | [duplicates.md](findings/duplicates.md) |
| DUP-4 | medium | duplicate | Four path normalisers with different rules | [duplicates.md](findings/duplicates.md) |
| DUP-6 | medium | duplicate | Two classes named `GitHub` and a third GitHub client in the updater | [duplicates.md](findings/duplicates.md) |
| INC-1 | medium | perf | The quarantined reader queues behind sub-agent turns in one 5-slot pool, so a tool step that needs it waits for other sub agents | [incident-subagents.md](findings/incident-subagents.md) |
| INC-2 | medium | bug | The fallback is on the same provider account as the main model, so a rate limit refuses both, and sub agents fail | [incident-subagents.md](findings/incident-subagents.md) |
| ITS-3 | medium | security | The dictation card can be replaced while the microphone stays open | [island-ts.md](findings/island-ts.md) |
| ITS-4 | medium | bug | `goToAlert` forces the "approval" view on a question card, and a decide on it loses the card | [island-ts.md](findings/island-ts.md) |
| ITS-5 | medium | bug | `approvalTarget` shows only 7 field names; MCP/unknown tools are approved by name alone, contradicting its comment | [island-ts.md](findings/island-ts.md) |
| ITS-6 | medium | bug | Question cards have no click guard | [island-ts.md](findings/island-ts.md) |
| OPS-2 | medium | bug | The restic retention (`forget --keep-daily/--keep-weekly --prune`) never removes anything: the remote repository grows for ever | [ops-db.md](findings/ops-db.md) |
| OPS-3 | medium | bug | One failing conversation stops the whole Discord mirror (cursor only advances after the whole pass; deleted message -> NotFound is never handled) | [ops-db.md](findings/ops-db.md) |
| OPS-4 | medium | bug | Backups are taken on the live shared connection from a worker thread and from the event loop | [ops-db.md](findings/ops-db.md) |
| OPS-5 | medium | bug | `clara-discord.service` restarts for ever on exit codes the bot documents as "starting again will not help" | [ops-db.md](findings/ops-db.md) |
| OPS-6 | medium | bug | `clara secrets rotate` runs while the server is up and can leave secrets under two different keys | [ops-db.md](findings/ops-db.md) |
| OPS-7 | medium | security | `scripts/build-web.sh` runs `npm ci` (with lifecycle scripts, with network) in a container that has the whole checkout mounted read-write, including `.dev/` (real key and data) and `.env` | [ops-db.md](findings/ops-db.md) |
| OPS-8 | medium | security | Release workflow: third-party actions pinned by moving tag, signing secret in a job that has run unpinned actions, no check that the tag is on `main` | [ops-db.md](findings/ops-db.md) |
| OPS-9 | medium | bug | Launcher rollback paths: still present from 2026-10-21 (`launcher.py:126` and `launcher.py:134`) | [ops-db.md](findings/ops-db.md) |
| OPS-10 | medium | bug | Event cursor is acknowledged before the bot has delivered the event (still present from 2026-10-21 `api/events.py:57`) | [ops-db.md](findings/ops-db.md) |
| PAK-3 | medium | security | The vault follows symlinks in four places outside `Vault.clean()` | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-4 | medium | perf bug | `LINK` regex is quadratic and runs on the event loop on model text (still present from 2026-10-21 `vault.py:36`) | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-5 | medium | perf | Search re-indexes the whole vault under the global DB lock; FTS deletes by `path` scan the whole index (still present from 2026-10-21 `vault.py:149`) | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-6 | medium | perf | Full vault walks and whole-vault reads run on the event loop | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-7 | medium | security perf | Model-supplied regex in `search_project` runs on the event loop with no limit (still present from 2026-10-21 `projects.py:157`) | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-8 | medium | bug | `OverflowError` from `whole_number` escapes `describe` and crashes the turn | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-9 | medium | perf | Attachment extraction (PDF, Word, pictures, base64) runs on the event loop | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-10 | medium | security | `day_activity` shows reminders and automation-run summaries from conversations and automations the viewer may not read | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-11 | medium | perf | Day reading scans the whole `messages` table and does per-conversation CPU on the loop | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-12 | medium | bug | Note writes never take `GitSync.lock` (still present from 2026-10-21 `vault.py:237`) | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-13 | medium | bug | A failing git history is reported as "no file that day" (still present from 2026-10-21 `packs/files.py:130`) | [packs-knowledge.md](findings/packs-knowledge.md) |
| RST-1 | medium | bug security | Relay pipe: no read timeout, and the accept loop gives up for good when it cannot create the next instance | [island-rust.md](findings/island-rust.md) |
| RST-2 | medium | bug | settings.json can be left truncated: Mochi's spot is saved outside the settings lock, and every save uses the same temp file name | [island-rust.md](findings/island-rust.md) |
| RST-3 | medium | security | `link_test` sends the stored Clara bearer token to any URL the calling page supplies | [island-rust.md](findings/island-rust.md) |
| RST-4 | medium | security | The command surface is not scoped per window; the "Settings only" checks cover three commands while their siblings are open to every window | [island-rust.md](findings/island-rust.md) |
| RST-5 | medium | bug | The relay can hold Claude Code for up to 110 s: no deadline on the connect phase of a permission request, and no hook-side wait for the app's "I have it" | [island-rust.md](findings/island-rust.md) |
| SEC-4 | medium | security | Workspace provenance marks miss ignored files, everything inside a nested repo, and copies, so quarantined content is read back raw | [security-core.md](findings/security-core.md) |
| SEC-5 | medium | security | Check-then-open race on workspace paths: only the last component is `O_NOFOLLOW` (still present from 2026-10-21 sandbox.py:177) | [security-core.md](findings/security-core.md) |
| SEC-6 | medium | security | Local-only conversations send text to Discord through `notify`, `remind` and `add_task` | [security-core.md](findings/security-core.md) |
| SEC-7 | medium | security | `search_history` reads local-only conversations | [security-core.md](findings/security-core.md) |
| SEC-8 | medium | security | A tainted turn can hard-delete or replace global facts | [security-core.md](findings/security-core.md) |
| SEC-9 | medium | security | A networked script's stdout reaches the model unread by the quarantined reader | [security-core.md](findings/security-core.md) |
| SEC-10 | medium | security | Secret scanner false negatives on common shapes | [security-core.md](findings/security-core.md) |
| SEC-11 | medium | security | Approval cards of the classes that send content out do not show the content (only `mail_send` does) | [security-core.md](findings/security-core.md) |
| SEC-12 | medium | bug | `git add -A` aborts for a path git refuses, so every later workspace commit fails; a script can cause it | [security-core.md](findings/security-core.md) |
| SEC-13 | medium | bug | Run/commit concurrency and cleanup gaps from the previous audit are still present | [security-core.md](findings/security-core.md) |
| SEC-14 | medium | bug/perf | Scripts can fill the disk, and the size walk and file scans run on the event loop (still present from 2026-10-21 sandbox.py:168) | [security-core.md](findings/security-core.md) |
| WEB-2 | medium | security | "Why it asks" (taint / raised reasons) sits after a summary that can be 24,000 characters; no max-height | [web.md](findings/web.md) |
| WEB-3 | medium | security | The trust decision for a file from outside is made on a rendering that hides content | [web.md](findings/web.md) |
| WEB-4 | medium | security | One unparsable `.gitignore` line makes the whole file's rules vanish, so ignored (often secret) files become "clear" (readable without a card) | [web.md](findings/web.md) |
| WEB-5 | medium | bug | Leaving the chat page does not stop its streams or timers; coming back attaches a second stream and the replayed `tool_requests` are answered again | [web.md](findings/web.md) |
| WEB-6 | medium | perf | Streaming re-renders the whole message through marked + DOMPurify + KaTeX at every token | [web.md](findings/web.md) |
| WEB-7 | medium | perf | The whole conversation, with every tool result, is fetched and kept in memory; only the DOM is windowed | [web.md](findings/web.md) |
| WEB-9 | medium | perf | Every event bumps one global counter that makes most pages reload everything; reloads are sequential, unguarded and unhandled | [web.md](findings/web.md) |
| WEB-10 | medium | bug | 29 write handlers have no error handling and there is no global rejection handler: failures are silent | [web.md](findings/web.md) |
| WEB-12 | medium | security | Signing out does not end the live stream; sign-out failure is swallowed | [web.md](findings/web.md) |
| AGT-6 | low | security | `search_history` hands text of tainted conversations to a clean turn without tainting it | [agent.md](findings/agent.md) |
| AGT-7 | low | security | The approval follow-up message makes outside text count as "addresses the person wrote" | [agent.md](findings/agent.md) |
| AGT-8 | low | security | Provider error text (can echo the prompt) is logged at WARNING/INFO and shown, against the "never its text" rule | [agent.md](findings/agent.md) |
| AGT-9 | low | security | Results of client-side tools are never tainted and never counted as private | [agent.md](findings/agent.md) |
| AGT-10 | low | security | The quarantined reader's model is chosen from the conversation's model, not the model of the turn | [agent.md](findings/agent.md) |
| AGT-11 | low | bug | The skill name regex accepts a trailing newline | [agent.md](findings/agent.md) |
| AGT-12 | low | bug | Two synchronous routes complete asyncio futures from a worker thread | [agent.md](findings/agent.md) |
| AGT-13 | low | security | `TextCalls` turns LongCat markup found in any provider's text into a tool call | [agent.md](findings/agent.md) |
| AGT-14 | low | bug | An expired fact blocks saving the same fact again (still present from 2026-10-21 facts.py:109) | [agent.md](findings/agent.md) |
| AGT-15 | low | bug | The summariser sees clipped, unescaped lines, while purge can delete the originals (still present from 2026-10-21 compaction.py:54) | [agent.md](findings/agent.md) |
| AGT-16 | low | perf | `Catalog.listing`/`shown`/`info` do 3 point queries per model, on the event loop | [agent.md](findings/agent.md) |
| AGT-17 | low | bug | Some loops have no bound: side-job model calls, calls per round, tool time | [agent.md](findings/agent.md) |
| AGT-18 | low | bug | `with_idle_timeout` mislabels a mid-stream stall when the first and idle waits are equal | [agent.md](findings/agent.md) |
| AGT-19 | low | bug | Retired provider backends are only closed at shutdown (still present from 2026-10-21 providers.py:296) | [agent.md](findings/agent.md) |
| AGT-20 | low | duplicate | Parallel helpers and constants | [agent.md](findings/agent.md) |
| AGT-21 | low | dead | Unused code | [agent.md](findings/agent.md) |
| AND-4 | low | security | Allow is available while the command is collapsed; the only other copy of the command is the lock prompt's subtitle | [island-android.md](findings/island-android.md) |
| AND-5 | low | security | `ShareDraft.clean` strips only five invisible characters | [island-android.md](findings/island-android.md) |
| AND-6 | low | bug | Wake-up lost when the screen comes on or the network changes during a poll (same pattern in both links) | [island-android.md](findings/island-android.md) |
| AND-7 | low | bug | A stopped `ClaraLink` can still report to the hub (stale poll thread) | [island-android.md](findings/island-android.md) |
| AND-8 | low | bug | Sockets are not closed when the TLS handshake fails | [island-android.md](findings/island-android.md) |
| AND-9 | low | bug | A finished dictation thread can wipe the next dictation's buffer | [island-android.md](findings/island-android.md) |
| AND-10 | low | bug | Poll and event threads catch only I/O failures; a runtime exception kills the app | [island-android.md](findings/island-android.md) |
| AND-11 | low | security | Clara link: bearer token only protected by system CAs, redirects followed, `http://` accepted | [island-android.md](findings/island-android.md) |
| AND-12 | low | security | The Clara token is not bound to the screen lock, and the Allow check has no cryptographic binding | [island-android.md](findings/island-android.md) |
| AND-13 | low | bug | Camera can stay bound if the scan screen is left before the camera provider is ready | [island-android.md](findings/island-android.md) |
| AND-14 | low | bug | A Deny tapped when the link is momentarily down is dropped with no answer sent | [island-android.md](findings/island-android.md) |
| AND-15 | low | perf | Polling cost: three requests per tick, no backoff while Clara is unreachable | [island-android.md](findings/island-android.md) |
| AND-16 | low | duplicate | Parallel code that can drift | [island-android.md](findings/island-android.md) |
| API-5 | low | security | The unauthenticated `POST /v1/auth/web-login` accepts a 16 MB body before the failure limiter looks at it | [api.md](findings/api.md) |
| API-6 | low | security | Unauthenticated requests are written to the traffic log with an unbounded path, through an unbounded queue | [api.md](findings/api.md) |
| API-7 | low | security | `FailureLimiter`: first `X-Forwarded-For` entry is believed, entries are never freed, and the scan is O(n) per failure on the event loop | [api.md](findings/api.md) |
| API-8 | low | security | Settings values that can carry credentials are returned verbatim to every token | [api.md](findings/api.md) |
| API-9 | low | bug | `%00` in an unauthenticated path returns 500 and logs a traceback (still present from 2026-10-21, api/web.py:53) | [api.md](findings/api.md) |
| API-10 | low | bug | Download file names with non-Latin-1 letters give a 500 (still present from 2026-10-21, workspace.py:61 and conversations.py:181), and the sanitiser is copied twice | [api.md](findings/api.md) |
| API-11 | low | bug | Event cursors accept values the database cannot store, and `Last-Event-ID` can crash the handler | [api.md](findings/api.md) |
| API-12 | low | bug | A crashed request bypasses the security-header, traffic and log middlewares and its traceback is logged twice | [api.md](findings/api.md) |
| API-13 | low | bug | 404 and 405 raised by the router use `{"detail": ...}`, not the documented `{"error": {...}}` | [api.md](findings/api.md) |
| API-14 | low | bug | asyncio primitives are resolved from threadpool threads (sync route handlers) | [api.md](findings/api.md) |
| API-15 | low | bug | The event cursor is acknowledged when the chunk is handed to the socket, not when the client got it (still present from 2026-10-21, api/events.py:57) | [api.md](findings/api.md) |
| API-16 | low | bug | Deque check-then-pop from several threads (still present from 2026-10-21, api/events.py:93 and auth/limiter.py:55) | [api.md](findings/api.md) |
| API-17 | low | bug | Dictation reads the client's `auto_send` before the transcription and uses it after (up to `dictation_timeout`, 300 s) | [api.md](findings/api.md) |
| API-18 | low | bug | `GET /v1/events` filters by client after applying `limit` | [api.md](findings/api.md) |
| API-19 | low | bug | Lifespan start-up is not inside the `try/finally` (still present from 2026-10-21, app.py:264) | [api.md](findings/api.md) |
| API-20 | low | bug | Without `CLARA_TIMEZONE` and without a readable zone link, every wall-clock time silently uses UTC (still present from 2026-10-21, timeutil.py:81) | [api.md](findings/api.md) |
| API-21 | low | bug | Unknown `CLARA_*` variables are ignored silently, and `_TOKEN` is not in the secret-name guard | [api.md](findings/api.md) |
| API-22 | low | perf | Repeated work on hot paths | [api.md](findings/api.md) |
| API-23 | low | duplicate | Console and API disagree on which secrets may be set | [api.md](findings/api.md) |
| API-24 | low | duplicate | The default model, side-jobs model, fallbacks and providers are set through three paths with different validation | [api.md](findings/api.md) |
| API-25 | low | duplicate | The SSE keepalive loop is written five times | [api.md](findings/api.md) |
| API-26 | low | duplicate | Scope guard and address computation re-implemented | [api.md](findings/api.md) |
| API-27 | low | duplicate | HTTP status picked by matching the text of an error message | [api.md](findings/api.md) |
| API-28 | low | duplicate | The list of client names exists in four places | [api.md](findings/api.md) |
| API-29 | low | duplicate | "Forms and their answers in a conversation" is built twice | [api.md](findings/api.md) |
| API-30 | low | dead | Unused code in the slice | [api.md](findings/api.md) |
| AUT-4 | low | bug | `catch_up` "latest"/"digest" for instants runs the oldest instants of a long outage, not the newest | [automations.md](findings/automations.md) |
| AUT-7 | low | bug | `Tasks._plan` writes the model's reminders over an edit or completion made while it was thinking (still present from 2026-10-21 `tasks.py:579`) | [automations.md](findings/automations.md) |
| AUT-8 | low | bug | A live listener drops an event that a worker thread published out of order (still present from 2026-10-21 `events/store.py:88`; the thread-safety half is fixed by `_hand`) | [automations.md](findings/automations.md) |
| AUT-9 | low | bug | `Automations._start` can leave a run marked `running` with no task | [automations.md](findings/automations.md) |
| AUT-10 | low | bug | The retry pause of a run does not end when the server stops | [automations.md](findings/automations.md) |
| AUT-11 | low | perf | Run rows of shared-conversation automations are never pruned; events of waiting runs are not protected; old migration copies stay forever | [automations.md](findings/automations.md) |
| AUT-12 | low | security | A GitHub webhook delivery can be replayed with a fresh `X-GitHub-Delivery` | [automations.md](findings/automations.md) |
| AUT-13 | low | bug | `automations.test` with a sample event whose `occurred_at` is not a date answers 500 | [automations.md](findings/automations.md) |
| AUT-14 | low | bug | A run cut by a stop in a shared conversation is never recognised as "did nothing" | [automations.md](findings/automations.md) |
| AUT-15 | low | bug | The startup of the server fails if the monthly restore reminder is missing and 200 reminders exist | [automations.md](findings/automations.md) |
| AUT-16 | low | duplicate | Parallel code that can drift | [automations.md](findings/automations.md) |
| AUT-17 | low | dead | Unused code | [automations.md](findings/automations.md) |
| CON-9 | low | bug | `ValueError` and `LookupError` escape the `WebError` contract | [connectors.md](findings/connectors.md) |
| CON-15 | low | security | GitHub text is only whitespace-flattened: invisible and Unicode-tag characters pass through events and tool answers | [connectors.md](findings/connectors.md) |
| CON-16 | low | security | Hidden-text stripping is partial in mail and absent for web pages | [connectors.md](findings/connectors.md) |
| CON-17 | low | security | Drive file ids are put in URLs unquoted, and one caller does not validate them | [connectors.md](findings/connectors.md) |
| CON-18 | low | security | An unconfirmed Google consent leaves a live refresh token in memory and at Google | [connectors.md](findings/connectors.md) |
| CON-19 | low | bug | `drive_client()` and `gmail_client()` cache only by refresh token, so a changed Google client id or secret is ignored until restart | [connectors.md](findings/connectors.md) |
| CON-20 | low | security | Outgoing mail attachments are not scanned for secrets, and their bytes are read after the approval | [connectors.md](findings/connectors.md) |
| CON-21 | low | security | The fetch approval card shows only the first 200 characters of the URL that is fetched whole | [connectors.md](findings/connectors.md) |
| CON-22 | low | bug | `GitHub.thread` ignores `read_chars` | [connectors.md](findings/connectors.md) |
| CON-23 | low | bug | Drive listings and searches are cut silently; paging loops are bounded by item count only | [connectors.md](findings/connectors.md) |
| CON-24 | low | bug | `github_branch`, `github_pr` and `github_issue` do not report a refused token | [connectors.md](findings/connectors.md) |
| CON-25 | low | bug | `web_fetch` is only offered when a search service is configured | [connectors.md](findings/connectors.md) |
| CON-26 | low | perf | Memory spikes before the size checks | [connectors.md](findings/connectors.md) |
| CON-27 | low | bug | Still present from 2026-10-21 (`gmail.py:206`): `asyncio.gather` without `return_exceptions` in `summaries` | [connectors.md](findings/connectors.md) |
| CON-28 | low | bug | Still present from 2026-10-21 (`gmail.py:308`): a backlog over `LISTING_MAX` (5,000) loses its oldest messages | [connectors.md](findings/connectors.md) |
| CON-29 | low | security | Still present from 2026-10-21 (`github.py:145`): `repo:`/`org:`/`user:` in a code-search query widen it past the added repositories | [connectors.md](findings/connectors.md) |
| CON-30 | low | perf | `set(old)` is rebuilt for every module in the Moodle activity watch | [connectors.md](findings/connectors.md) |
| CTR-5 | low | duplicate | The mapping of events, approvals and questions exists three times and already differs (TS `clara-map.ts`, Kotlin `ClaraMap.kt`, fixtures `tests/fixtures/clara.json`) | [contract.md](findings/contract.md) |
| CTR-6 | low | duplicate | Protocol constants and parsers repeated in Rust, Kotlin and the docs, with differences | [contract.md](findings/contract.md) |
| CTR-7 | low | bug | The island and the phone treat `http://` differently; Android has no clear-text rule of its own | [contract.md](findings/contract.md) |
| CTR-8 | low | duplicate | Settings shape: Rust `Settings` has five fields the TypeScript interface does not | [contract.md](findings/contract.md) |
| CTR-9 | low | duplicate | FEATURES.md section 15 and section 2 versus the code (documents, for the owner) | [contract.md](findings/contract.md) |
| DUP-5 | low | duplicate | Stored `packs` parsing is written three times and the default pack `["web"]` eight times; one parser is dead | [duplicates.md](findings/duplicates.md) |
| DUP-7 | low | duplicate | The Discord bot copies what the server already defines (same text, same numbers, no import) | [duplicates.md](findings/duplicates.md) |
| DUP-8 | low | duplicate/bug | The CLI and the Discord bot each have an API client with drifted error handling; credential files are read three ways and only one checks the mode | [duplicates.md](findings/duplicates.md) |
| DUP-9 | low | duplicate/dead | Writing a private file: the helper is unused and the pattern is written about 15 times | [duplicates.md](findings/duplicates.md) |
| DUP-10 | low | duplicate | Time helpers bypassed | [duplicates.md](findings/duplicates.md) |
| DUP-11 | low | duplicate/bug | Size formatting: one function twice, a third for characters, and decimal limits printed in binary units | [duplicates.md](findings/duplicates.md) |
| DUP-12 | low | duplicate/bug | The same patterns repeated: conversation id (8 copies, one dead) and the `^...$` plus `.match` idiom (14 uses) | [duplicates.md](findings/duplicates.md) |
| DUP-13 | low | duplicate | Tool names kept in tables that must follow the toolbox | [duplicates.md](findings/duplicates.md) |
| DUP-14 | low | bug/duplicate | The workspace upload body limit is a copy of a configurable setting and is too small for it | [duplicates.md](findings/duplicates.md) |
| DUP-15 | low | duplicate | Small identical helpers (each should exist once) | [duplicates.md](findings/duplicates.md) |
| DUP-16 | low | duplicate | Failure back-off written six ways | [duplicates.md](findings/duplicates.md) |
| DUP-17 | low | duplicate | Client-side file reading exists three times | [duplicates.md](findings/duplicates.md) |
| DUP-19 | low | duplicate | Numbers shared with the web client (all equal today; listed so a change touches both) | [duplicates.md](findings/duplicates.md) |
| INC-3 | low | perf | A 429 is not paced: the refused round goes to the fallback at once and the next round asks the main model again at once | [incident-subagents.md](findings/incident-subagents.md) |
| INC-4 | low | bug | The recorded duration of a model call, and the answer budget, include the wait for a slot | [incident-subagents.md](findings/incident-subagents.md) |
| ITS-7 | low | bug | Y/N ignore `mayAnswer`; key auto-repeat can approve the next card | [island-ts.md](findings/island-ts.md) |
| ITS-8 | low | bug | `State.resetFeed()` on a source switch drops Claude Code's waiting cards | [island-ts.md](findings/island-ts.md) |
| ITS-9 | low | bug | A permission card outlives an answer given in the terminal until the turn ends or 110 s pass | [island-ts.md](findings/island-ts.md) |
| ITS-10 | low | duplicate | Settings shape declared twice and already different | [island-ts.md](findings/island-ts.md) |
| ITS-11 | low | bug | Whole-object settings saves can overwrite a newer field from the other window | [island-ts.md](findings/island-ts.md) |
| ITS-12 | low | duplicate | Two near-identical three-row tickers | [island-ts.md](findings/island-ts.md) |
| ITS-13 | low | perf | Markdown re-parsed and re-rendered whole on every streamed token; chat history re-rendered on every message | [island-ts.md](findings/island-ts.md) |
| ITS-14 | low | perf | An unchanged status still wakes the whole island every 3 s | [island-ts.md](findings/island-ts.md) |
| ITS-15 | low | bug | Phone snapshot carries full file paths although its comments and tests say "a file is a name" | [island-ts.md](findings/island-ts.md) |
| ITS-16 | low | dead | `ALTGR_CHARACTERS` and `absenceInterval`; mislabelled shortcut hint | [island-ts.md](findings/island-ts.md) |
| ITS-17 | low | bug | Possible duplicate frame loops in the desktop Mochi window after hide/show | [island-ts.md](findings/island-ts.md) |
| ITS-18 | low | bug | `Dictation.stopAndSend` not wrapped: a throwing `recorder.stop()` leaves "Transcribing" stuck | [island-ts.md](findings/island-ts.md) |
| ITS-19 | low | security | Hardening notes (no exploit found) | [island-ts.md](findings/island-ts.md) |
| OPS-11 | low | perf | Updater does heavy synchronous work on the event loop | [ops-db.md](findings/ops-db.md) |
| OPS-12 | low | bug | Backups of kinds `pre-update` and `pre-migration`, and `.partial` files, are never pruned; `clara purge` text overstates what it removes | [ops-db.md](findings/ops-db.md) |
| OPS-13 | low | perf | Missing indexes on columns the code filters on (full table scans) | [ops-db.md](findings/ops-db.md) |
| OPS-14 | low | bug | Discord bot state file is written non-atomically; the SIGTERM close task is unreferenced (both still present from 2026-10-21) | [ops-db.md](findings/ops-db.md) |
| OPS-15 | low | duplicate | Same code or constants in two places that must agree | [ops-db.md](findings/ops-db.md) |
| OPS-16 | low | bug | A French message in the bot (project language rule is English) | [ops-db.md](findings/ops-db.md) |
| OPS-17 | low | dead | Legacy tables kept for ever and never read | [ops-db.md](findings/ops-db.md) |
| OPS-18 | low | bug | The live answer edit can exceed 2,000 characters and freeze | [ops-db.md](findings/ops-db.md) |
| OPS-19 | low | security | `install.sh` details | [ops-db.md](findings/ops-db.md) |
| OPS-20 | low | security | Systemd hardening gaps | [ops-db.md](findings/ops-db.md) |
| OPS-21 | low | security | The bot child inherits `CREDENTIALS_DIRECTORY`, the folder that holds the secrets store key | [ops-db.md](findings/ops-db.md) |
| OPS-22 | low | bug | `clara restore` details | [ops-db.md](findings/ops-db.md) |
| OPS-23 | low | bug | Smaller error-path gaps | [ops-db.md](findings/ops-db.md) |
| PAK-14 | low | bug | `_touch_updated` overwrites the line after an empty `updated:` (still present from 2026-10-21 `vault.py:348`) | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-15 | low | bug | Reading notes with `read_text` rewrites CRLF to LF on any edit (still present from 2026-10-21 `vault.py:260`) | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-16 | low | bug | `move()` corrupts invalid-UTF-8 notes and re-points links of other notes with the same name | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-17 | low | bug | `write_block` drops the rest of a note when the end marker comes before the start marker | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-18 | low | bug | `GitSync.close()` has no caller; `Vault` has no `stop()` (still present from 2026-10-21 `git.py:260`) | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-19 | low | bug | `vault_search` folder filter uses an unescaped `LIKE` and no separator | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-20 | low | bug | The vault git token is read once at start | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-21 | low | bug | `plan_set` washes the "written after outside content" mark when only the note changes | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-22 | low | security | The retention guard of `automation_update` parses a number out of text the model can write | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-23 | low | bug | `flag()` turns `1`, `"yes"`, `"1"` into `False` without telling the model | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-24 | low | bug | Text extraction quirks (all still present from 2026-10-21) | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-25 | low | perf | `DOCUMENT_BLOCK` is quadratic on many unclosed `<document` openers (still present from 2026-10-21 `attachments.py:108`) | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-26 | low | perf | Archive handling has no entry-count cap and holds the archive twice | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-27 | low | bug | `seed()` is not atomic (still present from 2026-10-21 `daily_note.py:71`) | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-28 | low | security | `read_created_file` and the vault tools give the gate the raw argument as target | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-29 | low | duplicate | The "what did the person approve" lookup is written three times | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-30 | low | duplicate | Two parallel lists of the pack tools that can drift | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-31 | low | duplicate | Two parsers of `git log --name-status/--numstat` output | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-32 | low | duplicate | Small helpers and constants implemented more than once | [packs-knowledge.md](findings/packs-knowledge.md) |
| PAK-33 | low | dead | Unused code (zero callers in `src/` and `tests/`, checked by grep) | [packs-knowledge.md](findings/packs-knowledge.md) |
| RST-6 | low | security | The TCP handshake authenticates the two ends at connection start only: payload and the `allow` answer are unauthenticated and unencrypted afterwards, so a relaying on-path process can flip a deny into an allow | [island-rust.md](findings/island-rust.md) |
| RST-7 | low | bug | A stray second `claude_ack` ends the long wait as a "timeout" and hands the question back to the terminal | [island-rust.md](findings/island-rust.md) |
| RST-8 | low | bug | A decision longer than the hook's 1024-byte read chunk can be lost: `disconnect()` right after an unflushed write | [island-rust.md](findings/island-rust.md) |
| RST-9 | low | bug duplicate | Five parallel timeout constants; the card outlives the app's wait, so a click in the last ~2 s does nothing | [island-rust.md](findings/island-rust.md) |
| RST-10 | low | bug | Install/uninstall removes the whole matcher group when it merely contains a hook whose command mentions `clara-hook`; the app ignores `CLAUDE_CONFIG_DIR` | [island-rust.md](findings/island-rust.md) |
| RST-11 | low | bug | settings.json write: the file is checked once, long before the rename; backups are never pruned | [island-rust.md](findings/island-rust.md) |
| RST-12 | low | security | Server-side `--install`: the backup and temp copies of settings.json are created world-readable and may overwrite an earlier backup | [island-rust.md](findings/island-rust.md) |
| RST-13 | low | perf | `unified_diff` allocates an (n+1)x(m+1) table of `usize`; a big settings.json aborts the whole app | [island-rust.md](findings/island-rust.md) |
| RST-14 | low | bug | Phone link: dead authenticated connections are only noticed after 20 minutes and each holds one of the 8 slots | [island-rust.md](findings/island-rust.md) |
| RST-15 | low | bug | Poll loop does not back off on 429/403, and the event stream gives up for good on a single 401 | [island-rust.md](findings/island-rust.md) |
| RST-16 | low | perf | Constant polling and a few avoidable per-call costs in link.rs | [island-rust.md](findings/island-rust.md) |
| RST-17 | low | perf | Cursor events are broadcast to every window at up to 62 Hz; Mochi's `desktop-cursor` is not clamped like the island's | [island-rust.md](findings/island-rust.md) |
| RST-18 | low | perf bug | A whole-system process snapshot per hook event until the session's window is found, on an async worker; pid reuse can pick a wrong window | [island-rust.md](findings/island-rust.md) |
| RST-19 | low | security | Log injection: the hook event name and `log_line` text are written to clara.log raw | [island-rust.md](findings/island-rust.md) |
| RST-20 | low | security | `open_url` hands the raw string to `rundll32 url.dll,FileProtocolHandler` | [island-rust.md](findings/island-rust.md) |
| RST-21 | low | security | The relay's "folder is ours only" guarantee rests on default ACLs; fallbacks silently use relative paths; a stale relay is kept without a retry | [island-rust.md](findings/island-rust.md) |
| RST-22 | low | bug | `chat_send` can leave a finished task handle in `chats` and loses the handle of a duplicate request id | [island-rust.md](findings/island-rust.md) |
| RST-23 | low | bug | A hung previous status line is "killed" but only its shell is | [island-rust.md](findings/island-rust.md) |
| RST-24 | low | duplicate | Logic written twice (or more) | [island-rust.md](findings/island-rust.md) |
| RST-25 | low | dead | IPv6 branches of the address filters are unreachable | [island-rust.md](findings/island-rust.md) |
| RST-26 | low | security | `copy_secret`: a thread per call, no cleanup at exit, a small race on the sequence number | [island-rust.md](findings/island-rust.md) |
| RST-27 | low | security | The relay opens the pipe at the default impersonation level (defence in depth) | [island-rust.md](findings/island-rust.md) |
| SEC-15 | low | security/perf | `secretscan` connection-string pattern is quadratic (still present from 2026-10-21 secretscan.py:23) | [security-core.md](findings/security-core.md) |
| SEC-16 | low | security | A call approved after its turn ended runs with a fresh, untainted context | [security-core.md](findings/security-core.md) |
| SEC-17 | low | bug | Approval limits are defined but not enforced | [security-core.md](findings/security-core.md) |
| SEC-18 | low | bug | A path component over 255 bytes crashes the turn | [security-core.md](findings/security-core.md) |
| SEC-19 | low | security | File names written by scripts are shown to the model raw, and a name can carry control characters | [security-core.md](findings/security-core.md) |
| SEC-20 | low | bug | Secret name check accepts a trailing newline | [security-core.md](findings/security-core.md) |
| SEC-21 | low | duplicate | Parallel definitions that can drift | [security-core.md](findings/security-core.md) |
| SEC-22 | low | dead | Unused definitions (verified with grep over `src/` and `tests/`) | [security-core.md](findings/security-core.md) |
| WEB-8 | low | perf | Attached files stay in memory as base64 for as long as the conversation is open | [web.md](findings/web.md) |
| WEB-11 | low | bug | A failed file read in `send()` leaves the chat stuck "busy" | [web.md](findings/web.md) |
| WEB-13 | low | bug | Any error in the first `/v1/auth/me` shows the Login page | [web.md](findings/web.md) |
| WEB-14 | low | bug | A malformed `%` sequence in the URL hash stops the whole app on "Loading..." | [web.md](findings/web.md) |
| WEB-15 | low | bug | Hard-coded "30 minutes" for Approve all next while the server length is a runtime setting; the countdown never ticks | [web.md](findings/web.md) |
| WEB-16 | low | a11y | Approval card has no accessibility semantics | [web.md](findings/web.md) |
| WEB-17 | low | duplicate | Parallel helpers and constants | [web.md](findings/web.md) |
| WEB-18 | low | bug | The four request paths in `api.ts` disagree on errors and 401 | [web.md](findings/web.md) |
| WEB-19 | low | bug | A stream that is left early is not cancelled | [web.md](findings/web.md) |
| WEB-20 | low | dead | Desktop notifications can never fire | [web.md](findings/web.md) |
| WEB-21 | low | security | still present from 2026-10-21 (api/web.py `%00`): `GET /%00` returns 500 | [web.md](findings/web.md) |
