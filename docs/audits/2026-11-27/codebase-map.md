# Codebase map — 2026-11-27

What each part of Clara and of the island does, and how the parts talk to each other. Written for the audit of the same day ([README.md](README.md)); the per-slice sections below come from the reviewers' maps, which were written from the code at Clara `main` `e4918e4` (v1.8.1) and the island `d541654`.

## The whole system

```
                        ┌──────────────────────── the owner's machine (Linux) ────────────────────────┐
 browser ── Tailscale ──┤ clara-server (FastAPI, 127.0.0.1:8765)                                       │
 (web/ Svelte site)     │   api/ ── middleware (auth before routing) ── routes                         │
                        │   agent/ turn loop ── llm/ providers ── tools/ Toolbox ── gate/ (modes,       │
 Discord ── bot process │      approvals, taint, grants) ── packs/ + connectors/ + workspace/ +         │
 (clara_discord/)  ─────┤      knowledge/ + memory/ + timekeeping/ + automations/                       │
                        │   db/ one SQLite connection · secrets/ AES-GCM · events/ bus · mirror/        │
 terminal (cli/) ───────┤   ops/ launcher, backups (restic), updater, tailscale, door (events only)    │
                        │   workspace/sandbox.py ── rootless Podman (sandbox/Containerfile)             │
                        └──────────────────────────────────────────────────────────────────────────────┘
        ▲ HTTPS + bearer token (script, --approvals all)              ▲ HTTPS + bearer token (script)
        │                                                             │
 ┌──── the island (Windows, ~/coucou_copy) ───────────────┐     ┌──── the phone (android/) ──────────────┐
 │ src-tauri/ link.rs: polls Clara every 3 s, event and   │     │ ClaraLink: same polls and streams as    │
 │   chat streams, dictation upload                       │     │   link.rs (3 s screen on, 20 s off)     │
 │ src/ TS pages: island, settings, desktop Mochi         │◄───►│ LinkClient: phone link to the island    │
 │ claude_code.rs: named pipe ◄── hook/ clara-hook.exe    │ TLS │   (pinned self-made certificate,        │
 │   (run by Claude Code on every hook event)             │     │   pairing token)                        │
 │ remote.rs: TCP + HMAC handshake ◄── clara-hook on a    │     │ DictationService (microphone, memory    │
 │   server over ssh -R / tailnet                         │     │   only)                                 │
 │ wire/: shared crate (pipe name, proofs, hook events)   │     └─────────────────────────────────────────┘
 └────────────────────────────────────────────────────────┘
```

- **One path for every conversation.** Web, Discord, terminal, island, phone and the server's own unattended runs all end in `Agent.turn()` (`src/clara/agent/turn.py`). Every tool call goes through `Toolbox.call` → `gate.decide` (floor, local-only limits, the conversation's mode, the taint verdict, the secret check). A held call becomes an approval that any client whose token may answer it can settle.
- **Trust boundaries.** Outside text (mail, web pages, GitHub, feeds, school sites, Drive) taints the turn and goes through the quarantined reader. Scripts run in rootless Podman and write the workspace, which the host then treats as untrusted. Tokens carry a client kind and an approval scope (`all`, `safe`, `none`).
- **The island and the phone are ordinary API clients.** They use `script` tokens and never send `X-Clara-Client`. The island also relays Claude Code's permission requests, which never touch Clara. The phone talks to Clara directly, and to the island only for Claude Code's requests.
- **Where to look first:**

  | To change… | Start in |
  |---|---|
  | a route | `src/clara/api/` |
  | a tool | its pack in `src/clara/packs/` or its connector's `tools.py` |
  | a verdict | `deploy/default-mode.toml` and `src/clara/gate/modes.py` |
  | the schema | `src/clara/db/migrations/` |
  | the island's view of Clara | `src-tauri/src/link.rs` and `src/source/clara-map.ts` |
  | the phone's view of Clara | `android/.../link/ClaraLink.kt` and `ClaraMap.kt` |

- **Shared helpers to reuse:** the list of the one true helper per concern is the "Duplicate logic and dead code" section below.

## Size

| Part | Lines |
|---|---|
| `src/clara` (Python server) | ~49k |
| `src/clara_discord` (bot) | ~2k |
| `web/src` (Svelte) | ~12k |
| `tests/` (pytest) | ~30k |
| Island: Rust (`src-tauri`, `hook`, `wire`) | ~11k |
| Island: TypeScript (`src` without `mochi`) | ~10k |
| Island: Android (Kotlin, main + tests) | ~34k |

Biggest server subsystems: connectors 9.0k, api 5.2k, agent 4.0k, automations 3.4k, packs 3.0k, knowledge 3.0k, ops 2.6k, gate 2.1k, workspace 2.0k.

# Clara server

## HTTP API, auth and server core

##### Modules
- `api/middleware.py` - four pure-ASGI middlewares. `AuthMiddleware` (token or cookie auth before routing, failure limiter, the open paths), `BodyLimitMiddleware` (per-path body caps, also counts chunked bodies), `TrafficMiddleware` (one metadata line per `/v1` request), `SecurityHeadersMiddleware`. Talks to `Services.tokens`, `web_sessions`, `limiter`, `traffic`.
- `api/common.py` - `ApiError`, error body shape, the three exception handlers (`HTTPException`, validation, catch-all 500), `Caller` (token + client label + web session), `client_label`, `failure()` (agent errors to HTTP), SSE helpers (`sse`, `with_keepalive`, `event_stream`).
- `api/auth.py` - web sign-in (`web-login` sets the HttpOnly/Secure/SameSite=Strict cookie), logout, `me`. Uses `auth/web.py`, `auth/limiter.py`.
- `api/web.py` - `GET /health` and the catch-all that serves the built Svelte site from `clara/web/dist` with a strict CSP.
- `api/chat.py` - chat as SSE (`/chat/stream`, optional `keep_running`) or one JSON (`/chat`), follow/stop a run, message during a wait, client tool results, document text extraction. Talks to `Agent`, `knowledge.attachments`, `skills`.
- `api/conversations.py`, `forms.py` (side panel, QCM, `ask_questions` replies), `goals.py`, `plans.py`, `commands.py`, `packs.py`, `retention.py` - conversation CRUD/messages/files and the pieces beside a conversation.
- `api/gate.py` - approvals (list, decide, Approve all next), grants, audit. `api/modes.py` - modes CRUD, tester, per-conversation/project/automation mode, and the shared `settled_by_you` scope guard.
- `api/events.py` - event SSE (`/events/stream`, per-token cursor), inbox, ack, client notifications (global 10/min). `api/event_sources.py` - event-source management and the public `POST /v1/events/{source_id}`. `api/door.py` - the second ASGI app (public Funnel listener) that serves only that route.
- `api/admin.py` - status, tokens, secrets, runtime settings, debug, console command, usage, live log SSE, stop/restart, backups, updates, client heartbeat, Discord page. `api/models.py` - providers and model pickers (`/admin/providers`, `/admin/models`).
- `api/automations.py`, `time.py` (reminders, tasks, booked calls), `memory.py`, `projects.py`, `workspace.py`, `vault.py`, `skills.py`, `feeds.py`, `connections.py` (GitHub token, Google/Gmail OAuth, Moodle, Auriga), `dictation.py`, `discord.py` (mirror routes for the bot) - thin routers over the services.
- `auth/tokens.py` - `Tokens`: `clara_<id>_<secret>` tokens, SHA-256 + constant-time compare, scopes `all|safe|none`, `TokenInfo.may_answer`. `auth/web.py` - `WebSessions` (30 days idle, 90 days max, hashed cookie secret). `auth/limiter.py` - `FailureLimiter` (10 failures/60 s block an address for 300 s) and `client_address` (trusts `X-Forwarded-For` from loopback).
- `app.py` - `build_services`, `wire`, `recover`, `create_app` (router list, middleware order, lifespan), `ClaraServer` (uvicorn with Clara's own signal handling), `prepare`/`main`/`extend`. `services.py` - the `Services` dataclass. `runtime.py` - `KNOBS`, live settings in the `settings` table. `settings.py` - env/`.env` parsing (`load_settings`, collects every problem). `console.py` - the `/command` console (`run`, `COMMANDS`) used by `clara-admin` and `POST /v1/admin/command`. `timeutil.py` - instants (UTC ISO) and wall-clock moments (`resolve_local`, `next_local`).

##### How it fits
uvicorn binds 127.0.0.1 (`proxy_headers=False`); `tailscale serve` proxies to it. Middleware order (outermost first): `SecurityHeaders` -> `Traffic` -> `BodyLimit` -> `Auth` -> routes; Starlette's `ServerErrorMiddleware` sits outside all of them. `AuthMiddleware` lets through every path that does not start with `/v1/` (the site, `/health`, `/docs` only with `CLARA_DEBUG`) plus `OPEN_PATHS` (`/v1/auth/web-login`, `/v1/connections/google/callback`) plus `POST /v1/events/<k+32 hex>`; everything else needs a bearer token, or a cookie that maps to a live `web_sessions` row AND `X-Clara-Web: 1`. It stores a `Caller(token, label, session)` in `scope["state"]`; routes read it with `caller(request)`. Authorization beyond "a live token" is done per route: `settled_by_you` (token `approvals == "all"`), `token.may_answer(level)`, `token.client == "web"`, `Caller.client` (the label from `X-Clara-Client`), `Caller.may_answer_questions`. All routers use the one shared SQLite connection directly from async code (documented design). SSE routes are `StreamingResponse`s built on `with_keepalive` (15 s `: keepalive`).
External dependencies: FastAPI 0.143 / Starlette 1.8 / uvicorn 0.54 / pydantic 2, python-dotenv, Pillow and pypdf (attachments), httpx (connectors), tailscale CLI (via ops).

##### Routes (197 decorators + the door app) and what each needs
Legend: `open` = no credentials; `T` = any live token (bearer, or cookie + `X-Clara-Web: 1`); `T:all` = token with `approvals == "all"` (`settled_by_you`); `T:web` = token of kind `web` (`token.client`); `S` = web-session cookie required (a bearer token gets 409); `Q` = `Caller.may_answer_questions` (label `web`, or a `script` token whose approvals is not `none`); `B` = label `discord` (`api/discord.py::_bot`); `T:level` = `token.may_answer(approval.level)`; `T:own` = only the token that opened the turn; `NOSCOPE` = open to every token although it changes what other tokens/secrets/the process can do (API-1).

- open: `GET /health`; `GET /{path:path}` (the site; `/v1/...` GET gives a JSON 404); `POST /v1/auth/web-login` (needs `X-Clara-Web: 1`, failure limiter); `GET /v1/connections/google/callback` (only redirects to `/#/connections?...`); `POST /v1/events/{source_id}` (the source's secret or GitHub HMAC, checked in `api/event_sources.py::receive`; also the only route of the door listener).
- Auth: `POST /v1/auth/logout`, `GET /v1/auth/me` - T.
- Chat: `POST /v1/chat`, `POST /v1/chat/stream` - T (a `mode` for a new conversation: T:all); `GET|DELETE /v1/conversations/{id}/run` - T; `POST /v1/conversations/{id}/run/messages` - T:web; `POST /v1/turns/{id}/tool-results` - T:own; `POST /v1/documents/extract` - T.
- Conversations: `GET|POST /v1/conversations` (POST with `mode`: T:all), `GET|PATCH|DELETE /v1/conversations/{id}`, `GET .../messages|sub-agents|files/{file_id}|panel|plan|goal|grants|mode`, `POST .../compact|title|version|goal|qcm/{ref}/answer|skip|retry`, `DELETE .../grants` - T; `PUT .../mode` - T:all; `POST .../questions/{ask_id}` and `GET /v1/questions` - Q.
- Approvals: `GET /v1/approvals` - T (rows filtered by `token.client`); `POST /v1/approvals/{id}/decide` - T:level (404 for classes the token's client may not see); `POST /v1/approvals/{id}/grant` - T:web + T:level; `GET /v1/audit` - T.
- Modes: `GET /v1/modes`, `GET /v1/modes/{name}`, `POST /v1/modes/test` - T; `POST /v1/modes`, `PUT|DELETE /v1/modes/{name}`, `PUT|DELETE /v1/modes/{name}/verdicts`, `PUT /v1/projects/{id}/mode`, `PUT /v1/automations/{id}/mode` - T:all.
- Events: `GET /v1/events/stream` (SSE), `GET /v1/events`, `POST /v1/events/ack`, `POST /v1/notifications` - T (the label picks which events a stream gets).
- Event sources: `GET /v1/event-sources`, `GET .../{source}/events` - T; `POST /v1/event-sources`, `PATCH|DELETE .../{source}`, `POST .../{source}/rotate` - T:all; `POST .../{source}/fire` - T (T:all when the source is trusted).
- Time: `GET|POST /v1/reminders`, `DELETE /v1/reminders/{id}`, `GET /v1/deferred`, `DELETE /v1/deferred/{id}`, `GET|POST /v1/tasks`, `GET|PATCH|DELETE /v1/tasks/{id}` - T.
- Automations: `GET|POST /v1/automations`, `GET|PATCH|DELETE /v1/automations/{id}`, `POST .../run|close|test`, `GET .../runs`, `GET /v1/trigger-events` - T.
- Memory: `GET|POST /v1/memory/facts`, `PATCH|DELETE /v1/memory/facts/{id}`, `POST .../confirm`, `GET /v1/memory/scopes` - T.
- Projects: `GET|POST /v1/projects`, `GET|PATCH|DELETE /v1/projects/{id}`, `POST|DELETE /v1/projects/{id}/files`, `GET .../file`, `POST .../github`, `POST .../sources/{sid}/sync`, `DELETE .../sources/{sid}` - T.
- Workspace: `GET /v1/workspace`, `/tree`, `/file`, `/log`, `/commits/{commit}`, `/runs`, `/provenance`; `PUT|DELETE /file`; `POST /upload`, `/undo` - T (the owner's own actions are not gated); `POST|DELETE /v1/workspace/trust` - T:all.
- Vault: `GET /v1/vault`, `/notes`, `/search`, `/note`; `POST /v1/vault/sync`, `/reindex` - T.
- Skills: `GET /v1/skills`, `/{name}`, `/{name}/status` - T; `POST /v1/skills`, `POST /v1/skills/preview`, `DELETE /v1/skills/{name}` - T:all.
- Feeds: `GET /v1/feeds` - T; `POST /v1/feeds/find`, `POST /v1/feeds`, `DELETE /v1/feeds/{id}` - T:all.
- Connections: `GET /v1/connections`; `PUT|DELETE /github`; `POST /github/repos`; `DELETE /resources/{id}`; `DELETE /google`; `DELETE /mail/{mailbox}`; `POST /moodle/start`; `PUT|DELETE /moodle`; `DELETE /auriga` - T (no scope check); `POST /google/start|finish|confirm`, `POST /mail/{mailbox}/start|finish|confirm`, `POST /auriga/start|finish` - S.
- Dictation: `POST /v1/dictation`, `POST /v1/dictation/transcribe`, `GET /v1/dictation/clients[/{client}]`, `POST .../clients/{client}/conversation` - T; `PUT /v1/dictation/clients/{client}` - T:all.
- Discord: `GET /v1/discord/sync`, `GET /v1/discord/live` (SSE), `POST /v1/discord/report`, `POST /v1/discord/event` - B; `GET /v1/admin/discord`, `POST /v1/admin/discord/test`, `POST /v1/admin/discord/resume`, `POST /v1/clients/heartbeat` - T.
- Models: `GET /v1/models` - T; `GET /v1/admin/providers`, `/admin/models`; `PUT /v1/admin/providers/{id}`, `POST .../check`, `PATCH /v1/admin/models`, `PUT /v1/admin/models/default|upkeep|fallbacks` - T, NOSCOPE for the writes.
- Admin (all NOSCOPE for the writes): `GET /v1/admin/status|tokens|secrets|settings|commands|usage|usage/history|backups|releases|alerts|logs/stream`; `POST /v1/admin/tokens`, `PATCH|DELETE /v1/admin/tokens/{name}`, `PUT|DELETE /v1/admin/secrets/{name}`, `PUT /v1/admin/settings/{key}`, `POST /v1/admin/debug|command|stop|restart|backups|update`.
- Misc read: `GET /v1/commands`, `/v1/packs`, `/v1/retention/preview` - T.

## Gate, secrets, workspace, sandbox, tools

- `src/clara/gate/__init__.py` — re-exports the gate API.
- `src/clara/gate/actions.py` — `Action`, `Situation`, `Decision`; `CLASSES` (class -> thresholds, description); the class sets `RAISED_WHEN_TAINTED`, `OUTSIDE`, `LEAVES_MACHINE`, `CHAT_ONLY`, `NOT_GRANTABLE`, `NOT_PUBLISHED`, `FOR_A_CONVERSATION`; `glob_regex`, `normal_target`, `literal_length`.
- `src/clara/gate/engine.py` — `Gate.decide` (floor, local-only, chat-only, mode verdict, secret raise), `floor()`, `args_digest`, `Audit` (writes `audit_log`, digest only).
- `src/clara/gate/modes.py` — `Line`/`Mode`/`Modes`: verdict lines with `(if tainted)` flavour, specificity, the default-mode TOML (`load_default`, `parse_default`, `complete`, `builtin_default`), DB-stored modes (create/update/delete/where/resolve).
- `src/clara/gate/approvals.py` — `Approvals`: `create`, `hold`/`wait`/`release`, `decide`, `_execute` (answer with nobody waiting), `finish`, `sweep` (every 10 s from `ops/upkeep.py`), `recover`, follow-up turns; `Approval` row type.
- `src/clara/gate/grants.py` — « Approve all next » grants (memory only, 30 min, web client, interactive turns).
- `src/clara/gate/allowances.py` — « Allow for this conversation » rows (`folder_sensitive` only).
- `src/clara/gate/outside.py` — `one_line`/`named`/`shown`/`plain`: keeps a stranger's words (mail subject, file name) in one fixed place of a summary.
- `src/clara/gate/legacy.py` — `clara mode import-legacy`: prints a default-mode file from the legacy level/rule tables (reads, writes nothing).
- `src/clara/secrets/__init__.py`, `secrets/store.py` — `SecretsStore`: AES-GCM per secret (name as AAD), key from file / systemd credential / env, raw 32 bytes or scrypt passphrase, check value, `rotate`, `KNOWN_SECRETS`, `SECRET_SOURCES`, `CONNECTION_TOKENS`.
- `src/clara/egress.py` — `PrivateText`: 4-word n-gram and identifier overlap between text the turn read privately and a search query.
- `src/clara/secretscan.py` — `PATTERNS`, `secret_kinds`, `looks_secret`, `mask`.
- `src/clara/workspace/paths.py` — `clean` (workspace path rules), `resolve` (lstat each component, refuse links), `open_read`/`open_write` (`O_NOFOLLOW` on the last component, regular files only).
- `src/clara/workspace/store.py` — `Workspace`: a git repo (git with no user/system config, private HOME, `-c core.fsmonitor=false`), `write/edit/move/delete/undo/commit`, `read_bytes/read_text/listing/search/log/show/conversation_files/changed`, size accounting.
- `src/clara/workspace/sandbox.py` — `Sandbox`: `podman_args`, `check`/`probe`, `run`/`_run`/`_spawn`, `skill_mount`, `recover`; talks to rootless podman, the workspace, the `ws_runs` table.
- `src/clara/workspace/provenance.py` — `Provenance`: `workspace_marks` (`quarantine`, `tainted`, trusted digest).
- `src/clara/workspace/present.py` — `present` card building (`canonical`, `split`, workspace/vault/drive cards).
- `src/clara/workspace/tools.py` — ten tools: `ws_list`, `ws_read`, `ws_search`, `ws_log`, `present`, `ws_write`, `ws_edit`, `ws_move`, `ws_delete`, `ws_run`; `describe` functions give the gate its class and targets.
- `src/clara/workspace/setup.py` — builds `Workspace`/`Provenance`/`Sandbox`, registers the tools, `ws_run` offered only when the sandbox is ready.
- `src/clara/tools/base.py` — `Tool`, `TurnState`, `ToolContext`, `Toolbox` (`call`, `execute`, `dispatch_approved`, `call_booked`, `run`): the single door every tool call goes through.
- `src/clara/tools/folder_tools.py` — four `Remote` tools that read a folder of the person's computer in the browser; `FolderGrants` (budget, clear names).
- `src/clara/tools/memory_tools.py` — `remember`, `forget`, `recall_facts`, `search_history`.
- `src/clara/tools/knowledge_tools.py` — `read_conversation_file`, project file tools, `qcm`, `ask_questions`.
- `src/clara/tools/time_tools.py` — `remind`, `list_reminders`, `cancel_reminder`, `notify`, `add_task`, `list_tasks`, `update_task`, `delete_task`.
- `src/clara/tools/discord_tools.py` — `discord_say`, `discord_forget` (only an approved request runs it).
- `src/clara/tools/days.py` — `resolve_day`.
- `sandbox/Containerfile` — python:3.12-slim + bash/coreutils/curl/git/make/sqlite3 + unpinned pip data libraries; no `USER` (the run sets `--user`).

How it fits: a tool's `describe(context, arguments)` makes an `Action` (class, level, targets, one-line summary, secret kinds). `Toolbox.call` asks `Gate.decide`, which applies the floor, the local-only and chat-only rules, then the conversation's mode (or the default mode file) with its `(if tainted)` flavour, then raises to `ask` for secret-looking content. `ask` becomes an `Approvals` row with the frozen arguments; the chat turn waits (10 min) or the server runs the call itself later (`approved_context`, unattended, up to 24 h). Workspace tools go through `paths.resolve`/`open_*` and every change is a git commit; `ws_run` runs `bash -c` in a rootless podman container (no network unless asked, read-only root, `.git` hidden by a tmpfs, empty env), and afterwards the host commits whatever the script changed and marks files by `git diff-tree`. Dependencies: rootless podman and its pasta networking, git, `cryptography` (AES-GCM, scrypt), SQLite through `Database`.

## Agent loop, models, memory, skills

##### agent/
- agent/turn.py (1780 lines) — `Agent`: the single path for every conversation. `plan()` (conversation, `Router.choose`, `TurnState`, hidden tools), `turn()`/`_turn()` (per-conversation lock via `_versioning`, question stored at send, `build_messages` + `_replay`, tool-round loop `max_tool_rounds`, `_fit` prompt fitting, `_model_round`, `_run_tools`/`_ask`/`_wait`/`_aside` (messages during a wait), `_keep_interrupted`, `_compact_locked`, `title`, `followup`, client tools `submit_results`). Talks to `Services` (conversations, facts, toolbox/gate, approvals, router, skills, reader, mirror).
- agent/model.py (314) — `ModelRunner.stream/complete`: chat/background slot semaphores, producer task + queue, first-token/idle timeouts (`with_idle_timeout`), `Budget` (answer time), fallback chain, usage/traffic rows, alerts for refused key / 402. Talks to `llm.Providers`, `ops` (usage, traffic, alerts).
- agent/runs.py (147) — `Runs`/`Run`: turns that go on without their client (keep_running), event log + followers, `tell()` for messages during a wait, `stop`/`cancel_all`.
- agent/compaction.py (104) — transcript lines (`message_line`, clips 1500/300/200 chars), `chunk_messages`, `summary_request`, `COMPACT_PROMPT`.
- agent/estimate.py (31) — char-based token estimates (`CHARS_PER_TOKEN` 3.5, `IMAGE_TOKENS`).
- agent/prompt.py (142) — `Persona` (file re-read on mtime), `PromptParts`, `render()` system prompt (facts, scoped facts, summary, news, plan), `SUB_AGENT` text.
- agent/reader.py (529) — `Reader`: the quarantined reader (a tool-less, memory-less model call returning one validated JSON report: `read` for page/document/mail, `gists` for lists), `Report.text()`, `check()`, `without_copied`, fail-closed `ReaderError`/`why_it_failed`.
- agent/subagents.py (438) — `SubAgents`: `delegate`/`stop` tools, child conversation per sub agent (`parent_id`), depth/number limits, report framed between random tag lines, `taints=True`; drives the child through `Runs`.
- agent/goals.py (525) — `/goal`: store (`goals` table), command parser, judge call (no tools, fails closed), `drive()` loop of turns inside one `Run`.

##### llm/
- llm/types.py (137) — `LlmChunk`, `ToolCall`, `LlmError(status, retry_after, code)`, `Capabilities`, `Backend` protocol, protocol/fit types.
- llm/openai.py (348) — `OpenAIBackend`: Chat Completions SSE for Gemini, DeepSeek, Mistral, OpenCode Go (`convert` messages, `stream`, `list_models`, Gemini native capabilities); uses `textcalls.TextCalls`.
- llm/ollama.py (175) — `OllamaBackend`: `/api/chat` NDJSON, `/api/tags`, `/api/show`, `/api/me`.
- llm/textcalls.py (75) — `TextCalls`: reads LongCat's `<longcat_tool_call>` markup out of streamed text.
- llm/providers.py (310) — `Provider` table (`build_providers`), `Providers` (enabled/usable, key from secrets store, backend cache by (provider, model, num_ctx), `forget_backends`, `check`, `list_models`).
- llm/router.py (112) — `Router.choose/upkeep/reader` (fallbacks, local-only rule), `Choice`, `NoModel`.
- llm/catalog.py (236) — `Catalog`: model listing cached 60 s, sizes/capabilities in the `models` table, windows, shown/hidden pickers.
- llm/retry.py (45) — which statuses/errors hand over to the next model (`moves_on`, `retryable`, `key_refused`).
- llm/opencode.py, llm/opencode_models.py (30, 55) — OpenCode model table (generated from models.dev): protocol, capabilities, window.
- llm/__init__.py (24) — re-exports.

##### memory/
- memory/conversations.py (806) — `Conversations`: conversations and the message tree (`active` path, versions), `history`, `messages_after`, summary state, `purge_summarised`, `taint`/`is_tainted`/`tool_names`, `add_question/add_answer/add_turn`, `search` (FTS), `close_unanswered`, `heal_versions`.
- memory/facts.py (404) — `Facts`: global/project/automation memory, source `you|model|tool`, confirm, supersede, expiry, forgotten tombstones, FTS search, scoped caps (`MAX_SCOPED_FACTS`, `MAX_WAITING_FACTS`).
- memory/retention.py (304) — `AutomationRetention`: age/count limits for the conversations of automation runs (plan, preview, chunked delete).

##### skills/
- skills/parse.py (475) — SKILL.md frontmatter (strict YAML subset) and zip reading with caps (`read_skill`), reserved names.
- skills/store.py (348) — `Skills`: DB store (`skills`, `skill_projects`, `skill_files`), `expand` (chat command), `run` (Clara runs one), `prompt_block`, `run_in`, summary skills line (`split_summary`/`with_skills`).
- skills/tools.py (160) — `skill_run` tool (class `skill_run` / `skill_pack`), instructions put in the conversation as a user message.
- skills/__init__.py (6) — re-exports.

##### How it fits (data flow)
An API/Discord/automation request reaches `Agent.plan` (conversation + model `Choice` with fallbacks + `TurnState`) and `Agent._turn`, which takes the conversation lock, stores the question, and builds the prompt: persona + `prompt.render` (facts, project, vault, connections, skills list, summary, approval news, plan) + `_replay` of the last `history_turns` turns + the new message. Each round `_fit` estimates size (compacts, drops old turns, omits old tool outputs), then `ModelRunner.stream` reads the model in a producer task through a queue (slots, timeouts, budget, fallback) from `OpenAIBackend`/`OllamaBackend`. Tool calls go to `Toolbox.call` (tools/base.py: gate decision, run, `turn.tainted = True` after a `taints` tool). Results are appended to the prompt and to `rows`, stored with `Conversations.add_answer`; after `done` the conversation may be summarised (`_compact_locked` → `compaction.py` → `set_summary` / optional `purge_summarised`). Taint is persisted by tool name (`Conversations.tool_names` over the conversation's rows) and by the `conversation_taint` table. `Reader` is called by tools to turn outside text into a validated report; `SubAgents` and `Goals` start further turns through `Runs`; `Skills` is a plain DB store whose text reaches the model only as a user message after a `skill_run`/command.

External dependencies: httpx (provider calls), SQLite via `db`, `secrets` store (provider keys), `gate` (Toolbox, Approvals, modes), `ops` (alerts, usage, traffic logs), `connectors`/`knowledge`/`workspace` (through tools), stdlib `zipfile` (skills).

## Connectors

All paths are under `src/clara/connectors/`.

- `__init__.py` — empty.
- `setup.py` — `install(s)` and `Connectors`: builds the clients from secrets (`github_client`, `drive_client`, `gmail_client`, `moodle_client`, `auriga_client`), keeps the OAuth `Flow`s (`new_flow`, `flow`), marks a connection `needs_reconnect` and raises its alert (`*_failed`), `auriga_relogin` (one password sign-in per lapse), builds the "Connected services" prompt block, registers all tools and their offer conditions. Talks to secrets, `connections`, alerts, packs.
- `store.py` — `Connections`: the `connections` and `resources` tables (GitHub repos, Drive folder); `repo(name)` is what limits GitHub to added repositories.
- `web.py` — `Web.search` (Brave, else SearXNG), `Web.get`/`fetch`: the SSRF guard (`resolve_public`, `public_address`: every resolved address must be public, request goes to the pinned IP with SNI and Host kept, redirects followed by hand up to 5, overall deadline 60 s, size cap), `_Text` HTML-to-text. httpx.
- `tools.py` — web (`web_search`, `web_fetch`), GitHub (`github_read/write/branch/pr/issue`) and Drive (`drive_*`) tools with their gate `describe()`; quarantined-reader hook for web results. Calls `web.py`, `github.py`, `drive.py`, `agent.reader`.
- `mail.py` — mail types, `clean_text`/`clean_line` (invisible/control character stripping), `addresses_in`, `decode_header_value`, `_HtmlText`/`html_to_text`, address/id/file-name validators, `build_mime`, `MailClient` (bearer HTTP client with 401 refresh and 429/503 retry).
- `gmail.py` — `Gmail(MailClient)`: Gmail REST (search, read, attachment, draft, send, labels, trash, `new_since` polling listing); message/part parsing (`message_of`, `summary_of`).
- `mail_tools.py` — the 14 `mail_*` tools (gate classes, quarantined reader for text and attachments, send limits, attachment save with provenance mark).
- `mail_watch.py` — `MailWatch`: inbox poll, cursor table `mail_cursors`, notifications, `mail.received` events for automations (`mail_event`).
- `drive.py` — `GoogleAuth` (token endpoint, revoke, PKCE helpers shared with Gmail and Auriga), `Drive` (list, search, read/export, create, update, trash, restore).
- `github.py` — `GitHub` REST client (read, search, diff, write, branch, PR, issue, watch helpers with ETag).
- `github_watch.py` / `github_events.py` — poll of pulls and branch heads per added repo into `github.pull_request` / `github.push` events; event builders shared with the webhook adapter `from_webhook`.
- `moodle.py` — `Moodle` (read-only allowlist of 7 web-service functions, token only to its own host, bounded paging, `download` with byte count and deadline), text cleaning of Moodle names (`moodle_text`, `languages`), token paste-back parser.
- `auriga.py` — `Auriga` (Keycloak refresh-token client with a lock, planning, grades), `AurigaAuth` (token endpoint, scripted login form with the kept password, never leaves Keycloak's host), JWT readers, paste-back parser.
- `school.py` — shared school types (`SchoolError`, `Event`, `Noted`, `school_year`, `line`).
- `school_tools.py` — `school_calendar`, `school_grades`, `moodle_courses`, `moodle_files`, `moodle_file_save`. Reading does not taint (owner's decision, DECISIONS "Moodle and Auriga").
- `school_watch.py` — poll of both school sites into `moodle.*` / `auriga.*` events; cursors in `school_cursors`.
- `feeds.py` / `feed_parse.py` — RSS/Atom follow list, poll loop, event building; expat reader that refuses any DOCTYPE, feed finder for pages. Fetches only through `Web.get`.
- `seen.py` — in-memory per-conversation memory of subjects/names shown (for approval cards).
- `forms.py`, `quizzes.py`, `asks.py` — not outside services: the `qcm` form model, its progress store (`quiz_*` tables) and the `ask_questions` pending-answers store. They live here only by history.

Data flow: the model calls a tool (`tools.py`, `mail_tools.py`, `school_tools.py`); the gate decides from `describe()`; the tool calls one client class, which calls the outside service over httpx (one `AsyncClient` per request, no shared pool). Text that comes back is cleaned (`mail.clean_*`, `moodle_text`, `feed_parse`) and for web, search results, mail and attachments handed to the quarantined reader; GitHub, Drive and school text goes to the conversation as is. Tools with `taints=True` mark the turn after a successful call. Four pollers (`mail_watch`, `github_watch`, `school_watch`, `feeds`) run on the upkeep loop, keep a cursor in SQLite and hand events to `automations.ingest(events, also=move)` so the cursor moves with the events. OAuth: Google consent is a browser flow bound to a web session (`Flow`, PKCE); refresh tokens are stored in `secrets` by `api/connections.py`; access tokens live in memory per client object. Auriga's refresh token is rotated and re-saved through `on_refresh`.

External dependencies: httpx (all HTTP), stdlib `html.parser`, `xml.parsers.expat`, `email`, `ipaddress`; services Gmail, Google Drive/OAuth, GitHub REST, Brave Search, SearXNG, Moodle (moodle.epita.fr), Auriga + Keycloak (EPITA), arbitrary public web and feed hosts. Internal: `knowledge.ingest.extract` (PDF/Word/text), `knowledge.projects.read_lines`, `agent.reader`, `gate.*`, `automations`, `workspace`.

## Automations, timekeeping, events, mirror

##### automations/
- `automations/__init__.py` — re-exports `Automations`, `Automation`, `SourceEvent`, `StoredEvent`, `KINDS`, `Stopping`.
- `automations/cron.py` (161) — five-field cron parser (`parse`, `Cron.matches/next_local/next_instant`), `L`, names, macros, Vixie day-or-weekday rule; resolves wall-clock minutes through `timeutil.resolve_local` (gap moves forward, repeated hour once).
- `automations/tree.py` (386) — the trigger: a tree of `event`/`cron`/`once`/`window`/`and`/`or`. `normalize` (checks, roles of cron nodes), `kinds_of`, `instants_of`, `next_instant`, `instants_between`, `evaluate` (-> `Verdict`), `words`. Uses `cron.py`, `matching.py`, `timekeeping/clock.read_moment`.
- `automations/matching.py` (171) — event-node filters: per-field RE2 (`google-re2`, linear time) patterns, `check` (validate/store), `judge`/`matches` (verdicts with reasons), `words`.
- `automations/events.py` (175) — `SourceEvent`/`StoredEvent`/`EventKind` and the `KINDS` table (mail.received, github.pull_request/push, moodle.*, auriga.*, feed.item), each with fields, read tools, template and `tainted` flag; `NOTIFY`.
- `automations/message.py` (184) — what a run is told: `message_of` (owner prompt + documents, then events as `<event>` JSON with `<`/`>` escaped, or reader gists via `quiet_block`), the `INSTRUCTIONS*` texts, `shown_of` (Discord origin lines), `fill` (notification templates).
- `automations/service.py` (1460) — `Automations(DueLoop)`: CRUD and validation, `ingest` (events + planned runs + source cursor in one transaction), `_plan`/`_admit` (catch_up, overlap, queue caps), `_due_instants` (cron/date instants since `reached_at`), `_start_queued` (one run per automation, `max_per_hour`, two pools of slots), `_start`/`_execute`/`_cut`/`recover`, waiting runs (`mark_waiting`, `finish_run`, `close_waiting`, `_remind`), `prune`, `test`, `describe`. Tables `automations`, `automation_runs`, `trigger_events`; publishes through `Events`; runner/closer injected by `setup.py`.
- `automations/setup.py` (204) — `install(s)`: `run_automation` (conversation per run or shared, `ChatRequest` unattended, `tainted` from the event kinds, `only_tools`, retries), `close_run`, `limits_of` (restrictions the agent applies to the follow-up turn after an approval), `gists_of` (quarantined reader for mail events).
- `automations/sources.py` (613) — `EventSources`: custom programs (bearer secret in the encrypted store) and GitHub webhook sources (HMAC-SHA256 of the body); create/rotate/trust/revoke, `admit`/`admit_signed`, `accept`/`accept_github`/`_read`/`_keep`/`_trim`, per-source limits (10 wrong proofs/min, 60 events/min, 1,000 waiting, 5,000 kept). Reached from `api/event_sources.py` and the public `api/door.py`.

##### timekeeping/
- `timekeeping/__init__.py` — exports. `timekeeping/clock.py` (47) — `read_moment`, `zone_of`, `local_text`.
- `timekeeping/dueloop.py` (71) — `DueLoop`: fire what is due, sleep until next/`wake`/30 s, retry backoff 1..30 s after an exception.
- `timekeeping/reminders.py` (233) — `Reminders`: stored text + UTC instant + wall clock/zone, daily/weekly/monthly repeats via `timeutil.next_local`, Clara-written announcement (`ClaraJobs.announce`) with a timeout fallback.
- `timekeeping/tasks.py` (764) — `Tasks`: to-do tree with sub tasks, deadline limits, a queue of reminders per task, planner/follower model jobs, `fire_due` -> `_send`.
- `timekeeping/deferred.py` (415) — `DeferredCalls`: booked tool calls (status pending/running/held/done/failed/refused/expired/cancelled), claimed with `UPDATE ... WHERE status='pending'`, each run a task through `app.run_deferred` -> `Toolbox.call_booked`; `recover` marks `running` as failed, `sweep` deletes after 30 days.
- `timekeeping/clara_jobs.py` (174) — `ClaraJobs`: tool-less announcement turn, task planning and follow-up one-shot model jobs.

##### events/
- `events/store.py` (244) — `Events`: stored notifications with live streams (`publish`, `listen`, `after`, per-token cursors, `acknowledge`, `prune`).
- `events/delivery.py` (66) — `say`/`started`/`discord_connected` helpers for runs shown in Discord.
- `events/routing.py` (133) — Discord categories -> channels (`category_of`, `route`, `check_routes`).

##### mirror/
- `mirror/clock.py` (10) — `bump` (revision clock, in the writer's transaction). `mirror/live.py` (29) — `Live` fan-out of in-flight answers. `mirror/text.py` (128) — Discord text for questions/answers/tool line, digest, `clip`.
- `mirror/service.py` (504) — `Mirror`: places (forums), `sync(since)`, `report` (bot -> ids/state), `Watch` (follows a turn), archive/thread events; used by `api/discord.py` and the bot.

##### How it fits
Sources (mail/GitHub/school/feed pollers, the events door, `POST /event-sources/{id}/fire`) hand `SourceEvent`s to `Automations.ingest`, which stores them (`UNIQUE(source,key)`), evaluates every enabled automation's tree and writes `automation_runs` rows plus the source's own cursor in one transaction. The `DueLoop` (`Automations.fire_due`) also turns cron/date nodes into runs (`reached_at`/`next_at` move with the runs in one transaction), expires old queued runs, and starts queued runs under the pace limits as asyncio tasks. A run is `agent.answer(ChatRequest(mode="unattended", tainted=…, only_tools=…))`; it ends `ok/failed/interrupted`, or `waiting` when it asked something. Results go out as `schedule`/`ask`/`notification` events through `Events` (routing to Discord channels by `events/routing.py`). Reminders, tasks and booked calls are three more `DueLoop`s. Hourly upkeep calls `Automations.prune`, `Events.prune`, `DeferredCalls.sweep`.
External: SQLite (single shared connection), `google-re2`, `zoneinfo`, the agent/gate/packs/reader (callbacks), the Discord bot over `/v1/discord/*`.

## Tool packs and knowledge

##### packs/
- `packs/__init__.py` (23) — re-exports `Pack`, `Packs`, `PACKS`, `BY_ID`, `DEFAULT`, `PackError`, `install`, `pack_tools`, `HistoryReader`, `DayConversations`, `day_bounds`, `french_date`, `read_day`.
- `packs/registry.py` (326) — the 15 `Pack` declarations (`web`, `second_brain`, `mail`, `github`, `school`, `qcm`, `day_conversations`, `day_activity`, `files_created`, `daily_notes`, `automations`, `deferred_calls`, `plan`, `ask_person`, `discord_thread`): id, label, tool-name set, `where` (chat / automation / both), `default`, `check(Services)` for "not usable now". `Packs`: `listing`, `check`, `starting_with` (a hook's allow-list to packs), `with_mode`, `active`, `run_of` (the automation run a conversation belongs to), `hidden` (the tool names to withhold from a turn). Talks to `Services`, `connectors.mail.PROVIDERS`, `events.delivery`, `modes`, `conversations`, table `automation_runs`.
- `packs/tools.py` (454) — `pack_tools(with_vault)` and `install(s)`: the tools `day_conversations`, `read_conversation`, `day_activity`, `files_created`, `read_created_file`, `daily_notes` (vault only), `ask_person`, `finish_run`, `discord_thread`; `install` also adds the tools of automations.py, feeds.py, deferred.py, plan.py to the toolbox.
- `packs/history.py` (492) — `HistoryReader`: conversations of a local day (`conversations`: budgeted, summarised through the side-jobs model when too long), one conversation in full (`read_conversation`), tasks/reminders/automation runs/gate actions of a day (`activity`); privacy filter `unreadable`/`can_read` (incognito never, local-only only for a local-only viewer). Reads tables `conversations`, `messages`, `audit_log`, `events`, `automation_runs`, `ws_runs`, tasks.
- `packs/files.py` (350) — `FilesReader`: catalogue of a day's files from four sources (workspace git history, vault git history, Drive `created_files`, `conversation_files`) and `read` of one (`ws:`, `vault:`, `attached:`; `drive:` is read by the tool). Talks to `workspace.git`, `vault.git`, `knowledge.ingest.extract`.
- `packs/automations.py` (538) — Automations pack: `automation_list/create/update/delete`; validation `_given`, request text `_creation`/`_change`/`_deletion`, retention preview, class `automation` (ask in chat, refused unattended, raised when tainted). Talks to `Services.automations`, `retention`, `mirror`.
- `packs/deferred.py` (271) — Booked calls: `deferred_book` (describes the booked tool's call, rejects `BOOKED_NEVER` tools, checks the gate verdict "as if unattended"), `deferred_list`, `deferred_cancel`; talks to `Services.deferred`, `toolbox.action`, `gate.decide`, `approvals`.
- `packs/feeds.py` (150) — `feed_follow` with a `prepare` step (looks at the feed only where `web_fetch` would run unasked) and a request that shows the feed and its latest titles; talks to `Services.feeds`, `connectors.feed_parse`, `gate`.
- `packs/plan.py` (260) — `Plans` store (table `plans`) and `plan_set`/`plan_update` with the "written after outside content" mark per step.
- `packs/daily_note.py` (116) — `seed(s)`: creates the daily "Bilan du jour" automation once (setting `daily_note_schedule`) and moves rows of `recaps_legacy` into runs.

##### knowledge/
- `knowledge/ingest.py` (484) — text extraction: `extract` (text/code, PDF via pypdf, `.docx` via ElementTree), `unpack` (zip into text files, per-entry `read_capped`), `clean_path`, ignore lists. Pure functions, no I/O.
- `knowledge/projects.py` (642) — `Projects`: projects, `project_files` (text copies in the DB), GitHub `project_sources`, prompt context (inline or listed), the model's tools' backends (`list_paths`, `read`, `search`), helpers `read_lines`, `search_pattern`, `fence`.
- `knowledge/attachments.py` (210) — `prepare(message, files)`: turns a message's files into pictures (Pillow, animation frames) and `<document>` blocks; `without_documents`, `documents_in`, digests.
- `knowledge/conversation_files.py` (131) — `ConversationFiles`: keeps the newest 20 files of a conversation (table `conversation_files`, BLOB data).
- `knowledge/github_snapshot.py` (127) — `GitHub.snapshot`: downloads a repository zipball through httpx (token as Bearer header), `parse_repo`, `check_ref`.
- `knowledge/vault/__init__.py` (41) — `install(s)`: builds `GitSync` + `Vault` from `CLARA_VAULT_PATH`, runs `reindex_sync()` once, registers the vault tools and the agent hooks (`vault_prompt`, `vault_opener`).
- `knowledge/vault/vault.py` (603) — `Vault`: name resolution and `clean` (hidden folders, `..`, symlinks refused), `notes()` walk, FTS5 index (`vault_notes`, `vault_fts`), `search`/`read`/`listing`, `write`/`edit`/`move`, daily notes (`daily_path` from `_clara/schema.json`, `daily`, `write_block`), `clean_links`, `conversation_notes`, `changes_on`, `prompt_block`.
- `knowledge/vault/git.py` (425) — `GitSync`: argv-list git runner (no shell), debounced push in a `threading.Timer`, rate-limited pull, `commit`, history queries (`changes`, `numstat`, `diff`, `conversation_changes`); an https token travels as `http.extraheader` in `GIT_CONFIG_*` environment variables.
- `knowledge/vault/tools.py` (302) — `open_second_brain`, `vault_search`, `vault_read`, `vault_list`, `vault_write`, `vault_edit`, `vault_daily`, `vault_daily_block`, `vault_move`; classes `read`, `vault_write`, `vault_destroy`.

##### How the pieces fit
A pack is only a name for a set of tools (`registry.py`); the tool objects live in `packs/*.py` (history, files, daily notes, plan, deferred, feeds, automations), in `knowledge/vault/tools.py`, and for web/mail/github/school/qcm in `connectors/` and `tools/` (only their names are declared in the registry). `Packs.hidden()` removes the tools of packs that are off or unusable before each turn; the gate still decides each call. The day-reading pack chain is `tools.py` -> `HistoryReader` (DB) and `FilesReader` (git logs of workspace and vault, `created_files`, `conversation_files`) -> `read_lines` from `knowledge/projects.py`. The vault chain is `vault/tools.py` -> `Vault` (files on disk + FTS5 index in the main SQLite DB) -> `GitSync` (git subprocesses, push by timer thread). `projects.py`, `attachments.py` and `conversation_files.py` all build on `ingest.py`. External dependencies: git (subprocess), pypdf, Pillow, httpx, SQLite FTS5, systemd-independent.

##### Gate declarations (checked by importing `static_tools()` and reading each describe function)
All 45 tool names listed in `Pack.tools` exist, and none belongs to two packs. No write/send/delete tool in this slice is declared read-only: `mail_send` (class `mail_send`), `automation_create/update/delete` (`automation`), `deferred_book` (`deferred`, level of the booked call), `feed_follow` (`feed_follow`), `vault_write/edit/daily/daily_block` (`vault_write`), `vault_move` and write mode delete/replace (`vault_destroy`), `discord_thread` (`discord`). `plan_*`, `ask_person`, `finish_run`, `deferred_cancel`, `qcm` are class `memory` (Clara's own records; `ask_person` publishes to Discord but limits itself to the web surface when local-only, `packs/tools.py:233-234`). `mail_attachment_save` writes a workspace file under class `mail_read` with level `write` and a `ws:` target; this is documented in `connectors/mail_tools.py:5` and is outside this slice. The weaknesses found are not wrong classes but missing checks inside a class: see PAK-1 (`read_created_file`) and PAK-2 (`vault_edit`).

## Database, ops, CLI, dictation, Discord bot, deploy, CI

##### db (src/clara/db)
- `db/connection.py` — `Database`: ONE shared `sqlite3.Connection` (`check_same_thread=False`, autocommit mode) behind a `threading.RLock`; helpers `execute/executemany/all/one/value/insert`, `transaction()` (BEGIN IMMEDIATE, nested calls join, rollback on any exception). PRAGMAs: WAL, synchronous NORMAL, foreign_keys ON, secure_delete ON, busy_timeout 5000. Talks to: every service.
- `db/lock.py` — `InstanceLock`: `flock` on `run/clara.lock` (one server per data folder); used by the server and by the stopped-server CLI commands.
- `db/migrate.py` — numbered migrations (`NNNN_name.sql|py`, must be 1..N with no gap, checked at import: `LATEST_VERSION`), `PRAGMA user_version`, `migrate(path, backup_dir)` (backup first through SQLite's backup API, each migration in one transaction with the new version, `SchemaTooNew` refusal), `backup_database(connection|path, dest)`.
- `db/migrations/0001..0041` — append-only schema. 0032 is a Python migration (schedules + hooks -> automations, needs `re2`). Rebuild-style migrations (0004, 0008, 0014, 0022, 0023, 0030, 0037) copy `resources`/`connections` aside before DROP because foreign keys are ON. I ran all 41 on a scratch database (never on `.dev`): schema version 41, no gap, no collision on `main`.

##### ops (src/clara/ops)
- `backups.py` — `Backups`: nightly local backup (`daily/`, Sunday copy to `weekly/`, `manual/`), `verify()`, optional restic remote (`remote()`, `init_remote()`), `listing()`.
- `updater.py` — `Updater`: lists GitHub releases, downloads, checks SHA256SUMS and (optional) Ed25519 signature, `safe_extract`, builds a venv with uv, preflight against a DB copy, pulls the sandbox image, pre-update backup, writes `run/update.json`, exits 75.
- `launcher.py` — `clara-launcher` (what systemd runs): starts `clara-server`, handles exit 75 (switch `current`, wait for /health + boot id, roll back and restore DB if the schema moved) and 76 (restart).
- `lifecycle.py` — stop/drain state machine and exit codes. `upkeep.py` — loops (approvals 10 s, minute checks, incognito/retention 10 min, hourly pruning, mail/GitHub/school/feeds polls, systemd watchdog). `systemd.py` — sd_notify without a dependency.
- `tailscale.py` — `tailscale serve` mapping, Funnel guard, events-door Funnel mapping. `door.py` — second uvicorn on 127.0.0.1 for `POST /v1/events/<id>` with a per-request read deadline.
- `discord_bot.py` — supervises `python -m clara_discord.bot` as a child process (autostart mode), builds its environment. `discord_report.py` — what the bot's heartbeat reports (memory only).
- `alerts.py` (alert events with cooldown, `alert_resolved`), `logstream.py` (in-memory log ring for the Admin Logs tab, secrets masked), `traffic.py` (JSONL metadata log on a writer thread, debug-content file 0600), `status.py` (status probe, disk), `usage.py` (usage_log), `private.py` (0700/0600 checks and hardening of the data folder), `setup.py` (wires the above into `Services`).

##### cli (src/clara/cli)
- `ops.py` — `clara` command: `token`, `secrets` (new-key/list/set/unset/rotate), `mode import-legacy`, `school`, `event`, `doctor`, `backup`, `restore`, `migrate`, `purge`, `preflight`. Talks straight to the database (offline commands take the instance lock).
- `common.py` — token file (`~/.config/clara/token`, refused when group/other readable, written 0600), small httpx client `Api`. `chat.py` (clara-chat, terminal client with optional local read-only tools), `admin.py` (clara-admin console), `dictate.py` (records with `arecord`/`parecord`, sends WAV).

##### dictation (src/clara/dictation)
- `__init__.py` — `Dictation` service (one at a time, body read with a byte cap and a 120 s upload timeout, client-gone watcher), error classes with HTTP status. `process.py` — `ProcessTranscriber`: a child `python -I -m clara.dictation.worker`, audio on stdin, one JSON line on stdout, killed on timeout/cancel, env reduced to PATH/LD_LIBRARY_PATH. `worker.py` — the child: rlimits (AS, CPU, no core, no file writes) set before reading, PyAV decode with a real-length cap, faster-whisper offline. `models.py` — model folder, `/dictation fetch-model` download. `clients.py` — per-client dictation state (`dictation_clients` table). `setup.py` — install.

##### clara_discord (src/clara_discord)
- `bot.py` — `ClaraBot(discord.Client)`: owner-only, one server; #general, #notification, #approval (buttons via `DynamicItem`), #alerts; `relay()` consumes `/v1/events/stream`, `tidy()` hourly cleanup of its own messages, `heartbeat()`, slash commands (`/new /status /tasks /reminders /tools /skill /approvals`), voice messages -> `POST /v1/dictation`, state file (`discord-state.json`) + flock. Exit codes 0/2/3.
- `mirror.py` — `Mirror`: polls `GET /v1/discord/sync?since=` every 5 s, makes categories/forums/threads/messages and reports ids back (`/v1/discord/report`, `/event`); `live()` follows `/v1/discord/live` to edit the answer while it is written.
- `api.py` — `Clara` async httpx client (bearer token, `X-Clara-Client: discord`, SSE `stream`). `settings.py` — env + systemd credentials (`discord-token`, `clara-token`).

##### scripts, deploy, CI, pyproject
- `scripts/build-release.sh` (wheel + hash-pinned lock + tarball + manifest + SHA256SUMS + optional Ed25519 signature, then re-checked with the updater's own code), `build-web.sh` (npm in a pinned Node image), `release_signing.py`, `dictation-bench.py`, `discord_live_check.py`, `refresh_opencode_models.py` (generates a Python table with `json.dumps`, safe).
- `deploy/install.sh` (first install as root), `clara.service` (runs the launcher), `clara-discord.service` (alternative to autostart), `clara.sysusers.conf`, `clara.env.example`, `default-mode.toml`.
- `.github/workflows/ci.yml` (lint, tests 3.12/3.13, web build, Podman sandbox test, unsigned release dry run), `release.yml` (tag `v*.*.*`: sandbox image to ghcr, build, sign, `gh release create`), `dependabot.yml` (actions, uv, npm weekly).
- `pyproject.toml` — hatchling, Python >= 3.12, extras `discord` and `dictation`, ruff `E,F,I,B,UP,S,ASYNC,G,RUF100`.

**Data flow.** The server owns the single SQLite connection; every async caller uses it directly under the RLock, and cross-process work (CLI, launcher restore, preflight) opens its own connection with the instance lock held or on a copy. Backups go through SQLite's backup API into `backups/{daily,weekly,manual,pre-update}` and the migration backups into `backups/`; the updater/launcher hand over through `run/update.json` and exit codes. The Discord bot is an ordinary API client: it reads the event stream (`/v1/events/stream`, cursor acknowledged server side), polls the mirror sync, and posts what Discord needs; it keeps only a small JSON state file. Dictation audio never touches disk: server memory -> child stdin -> JSON line.

**External dependencies.** SQLite (WAL, FTS5), discord.py, httpx, uvicorn, restic, tailscale CLI, podman, uv, GitHub Releases API, faster-whisper/PyAV (extra), systemd (credentials, watchdog, notify), npm (web build, in a container).

## Duplicate logic and dead code (cross-cutting)

The shared helper that already exists for each concern ("the one true helper"). Reuse these; the findings below are the places that do not.

- Time: `timeutil.py` (`utcnow`, `iso`, `now_iso`, `parse_iso`, `zone`, `parse_local`, `resolve_local`, `next_local`, `human`) and `timekeeping/clock.py` (`zone_of`, `read_moment`, `local_text`). `Settings.zone()` (settings.py:203) is the home zone.
- Free text of strangers: `gate/outside.py` (`one_line`, `named`, `shown`, `plain`) for approval cards; `connectors/mail.py` (`clean_text`, `clean_line`, `_INVISIBLE`) is the broader invisible-character table; `secretscan.py` (`secret_kinds`, `looks_secret`, `mask`) is the only secret-shape table; `egress.py` (`PrivateText`) the private-text screen.
- Tool arguments: `tools/base.py` (`ToolError`, `acts_as`, `fixed`, `whole_number`, `optional_number`, `flag`, `texts`).
- Numbered file reads: `knowledge/projects.py::read_lines` (used by workspace, vault, mail, GitHub, Drive tools); `search_pattern` and `matching_lines` live there too.
- Token estimates: `agent/estimate.py` (`CHARS_PER_TOKEN`, `estimate_tokens`, `estimate_prompt_tokens`).
- JSON object out of a model's answer: `agent/reader.py::parse_object` (robust). Linear-time user regexes: `automations/matching.py` (RE2, `google-re2` is a dependency).
- Model failure classification: `llm/retry.py` (`retryable`, `moves_on`, `key_refused`, `status_of`).
- SSE and API errors: `api/common.py` (`sse`, `with_keepalive`, `ApiError`, `error_body`).
- Private files and modes: `ops/private.py` (`private_dir`, `harden_tree`, `problem_with`, `check_private`); consistent DB copy: `db/migrate.py::backup_database`.
- Workspace paths and sizes: `workspace/paths.py` (`clean`, `resolve`, `open_read`, `open_write`), `workspace/store.py` (`human_size`, `looks_binary`).
- Packs: `packs/registry.py` (`PACKS`, `BY_ID`, `DEFAULT`, `Packs.check/active/starting_with`). Event routing: `events/routing.py` (`CHANNELS`, `CHOICES`, `TEST_SOURCE`, `CATEGORIES`, `category_of`, `route`), `events/delivery.py` (`STARTED_SOURCE`). Client names: `auth/tokens.py::CLIENTS`. Conversation id: `memory/conversations.py::new_id`.
- No shared helper exists (each is copied): HTTP clients and retry (CON-31), HTML-to-text (CON-34), one-line truncation (DUP-3), path normalising (DUP-4), conversation-id and repository-name patterns (DUP-12), the Discord/CLI API clients (DUP-8).


# Clara web client

## Svelte web client

Client (all under web):

- `index.html`, `vite.config.ts`, `svelte.config.js`, `public/theme.js` — Vite + Svelte 5 (runes) build into `src/clara/web/dist` (assetsInlineLimit 0, no sourcemaps); `theme.js` is the only classic script (applies the saved theme before first paint, reads `localStorage` only).
- `src/main.ts`, `src/App.svelte` (220) — mounts the app; hash router (`readRoute`), `check()` (`GET /v1/auth/me`), 20 s `/health` ping, rail/drawer, toast list, mounts `<Chat/>` or one page at a time (`{#if current.path === '/chat'}`); starts `listen()` once signed in.
- `src/lib/api.ts` (189) — the only fetch layer: `api.get/post/put/patch/del` (same-origin, `X-Clara-Web: 1`, JSON errors as `ApiError`, GET timeout + 2 retries via `retry.ts`), `postAudio`, `download`, `saveBlob`, `stream()` (SSE over fetch, one `data:` JSON per event), `when/localInput/size/zone` helpers.
- `src/lib/retry.ts` — `within` (timeout + abort chaining) and `retrying` (backoff); `src/lib/state.svelte.ts` — shared `$state`: `session`, `route`, `live` (connected, approvals, alerts, feed capped 50, settled capped 100, `refresh` counter), toasts, rail, hash router; `src/lib/live.ts` — the `/v1/events/stream` loop with backoff 1 s..30 s, `loadPending()`, toasts and desktop `Notification`; `src/lib/grants.svelte.ts` — "Approve all next" state; `src/lib/dialog.svelte.ts` + `components/Dialog.svelte` — one native `<dialog>` for confirm/prompt.
- `src/lib/markdown.ts` (80) — `markdown` action (marked 18 -> DOMPurify -> `innerHTML`, KaTeX drawn with DOM calls, links forced to `_blank`/`noopener noreferrer`) and `inlineMath` (textContent + KaTeX, used by the quiz views).
- `src/lib/folders.ts` (451) + `grepWorker.ts` — answers the server's `folder_list/find/grep/read` tool calls from a folder the owner opened with `showDirectoryPicker` (path check, `.gitignore` rules -> regex, hidden/ignored marking that decides which files the server may read without a card, regex grep in a worker with a 2 s kill).
- Pure helper modules, each with a `tests/*.test.mjs`: `tools.ts` (one line per tool call, outcome from result text), `turns.ts`, `goal.ts`, `plan.ts`, `skills.ts` ("/" menu), `qcm.ts`, `dictation.ts`, `documents.ts`, `feeds.ts`, `sources.ts`, `trigger.ts`, `subagents.ts`, `modes.ts`, `memory.ts`, `automation.ts`; display-only: `panel.svelte.ts`, `display.svelte.ts`, `theme.ts`, `icons.ts`, `modeList.svelte.ts`. `localStorage` holds only UI prefs (theme, panel/rail folding, shown clients); never a token.
- `src/pages/Chat.svelte` (1650) — the chat: loads a conversation (`/conversations/{id}`, `/messages?calls=true`), draws it newest-first 5 exchanges at a time in a virtual window (spacers + ResizeObserver), sends via `POST /v1/chat/stream` (`keep_running`), re-attaches to a running answer via `GET /conversations/{id}/run`, handles ~25 event types in `follow()`, folder tool calls (`tool_requests` -> `POST /v1/turns/{id}/tool-results`), side panel, goal/plan/sub-agent polling, attachments, `/` menu, dictation.
- Other pages: `Automation` (912, trigger tree editor, runs, retention preview, 5 s poll while a run is going), `EventSources`, `Modes` (verdict table + "Waiting" tab that lists `live.approvals` with `ApprovalCard` + history), `Projects`, `Skills`, `Connections` (Google/GitHub/Moodle/Auriga/mail OAuth starts), `Admin` (status, tokens, secrets, settings, backups, updates, logs, admin command line), `Tasks`, `Feeds`, `Models`, `Usage`, `Dictation`, `Memory`, `Library` (Workspace + Vault tabs), `Login`.
- Components of note: `ApprovalCard` (71, renders `approval.summary` and `reason`, Allow once / Approve all next / Allow for this conversation / Refuse once, follows `live.settled`), `PresentCard`, `PlanCard`, `SidePanel`, `QuizView`, `AskQuestions`, `MicButton` (microphone lifecycle, well guarded), `LogStream` (admin log SSE with its own reconnect loop), `Workspace`, `Vault`, `Discord`, `Facts`, `ConversationRail`.

Serving and headers (server side, read for this slice):

- `src/clara/api/web.py` — `GET /{path:path}` serves `web/dist` files (`resolve()` + `is_relative_to` guard) else `index.html`; every file gets `CSP = default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'`. Hashed `/assets/` are `immutable`, the rest `no-cache`.
- `src/clara/api/middleware.py:261-300` — `SecurityHeadersMiddleware` adds nosniff, no-referrer, X-Frame-Options DENY, COOP same-origin, Permissions-Policy (microphone self). Auth is a bearer token or the `clara_session` cookie plus mandatory `X-Clara-Web: 1` (middleware.py:127-142).
- `src/clara/auth/web.py`, `src/clara/api/auth.py:27-46` — session secret (32 random bytes, only its SHA-256 stored), cookie `HttpOnly; Secure; SameSite=Strict; Path=/`, 30 days idle / 90 days max, dies with its token.
- `src/clara/api/workspace.py:95` — raw file download is an attachment with `Content-Security-Policy: sandbox`.

Data flow: browser loads the static bundle (public), `check()` calls `/v1/auth/me` with the cookie + header; `listen()` opens one long `GET /v1/events/stream` (approvals, alerts, reminders, server state) and every non-server event bumps `live.refresh`, which most pages and the chat watch with `$effect` to reload their data. A chat turn is a `POST /v1/chat/stream` read through `stream()`; model text goes through markdown.ts into `innerHTML`; approvals arrive as an `approval` event in that stream (rendered inline with `ApprovalCard`) and as events on the global stream (badge, Modes > Waiting). Dependencies: svelte 5, marked 18, dompurify 3.4, katex 0.16 (no router, no store library).

Security review result for the points the brief asks about (no finding unless listed below): no `{@html}`, `outerHTML`, `eval`, `document.write` anywhere in `web/src`; the only `innerHTML` is `markdown.ts:40` after `DOMPurify.sanitize` (style attr and tags style/form/input/button/iframe forbidden; images can only load from self/data/blob because of the CSP; `javascript:` is removed by DOMPurify and blocked by the CSP anyway); KaTeX runs with `trust` unset; the quiz views use `textContent`; feeds, skills, logs, tool results, plan text are all drawn with text interpolation. The CSP has no `unsafe-inline`/`unsafe-eval`; Svelte dynamic styles use `style:` (CSSOM, allowed). The token is never in JS or storage (only its name, `session.token`); the cookie is HttpOnly. No third-party origin is contacted.


# Island

## Rust: Tauri shell, Claude Code relay, phone link

##### wire/ (crate `clara-wire`, shared by app and relay)
- wire/src/lib.rs — `HOOK_EVENTS` (event, hook timeout), `GREETING`/`MAX_LINE`, `proof()` (HMAC-SHA256 hex of "who cnonce snonce"), `same()` (hand-rolled constant-time compare), `win::pipe_name()`/`current_user_sid()`/`token_sid()` (pipe `\\.\pipe\clara-hud-<SID>`). Talks to: Win32 token APIs, `hmac`/`sha2`.

##### hook/ (`clara-hook`, the relay Claude Code runs on every hook event; Windows exe and a Linux musl build for servers)
- hook/src/main.rs — entry. Reads hook JSON on stdin, `prepare()` (drops `tool_response`/`tool_output`/`transcript_path`, caps strings at 2000 bytes, keeps edit text of finished Edit/Write whole up to 256 KiB), `talk()` (connect, write one line, for `PermissionRequest` wait for an answer line). Worker thread + `recv_timeout` budget (2 s fire-and-forget, 110 s for a permission request). Prints only through `reply::stdout`.
- hook/src/reply.rs — the only place that prints to Claude Code: `allow`/`deny`/`{"answers":..}` -> documented `hookSpecificOutput` JSON; anything else prints nothing. `answers_fit()` checks answers against the AskUserQuestion options.
- hook/src/win.rs — Windows `connect()`: opens `\\.\pipe\clara-hud-<sid>` (retries 15 ms up to 300 ms on ERROR_PIPE_BUSY), then checks the server process' SID equals ours before sending anything.
- hook/src/remote.rs — Linux/other `connect()`: reads `~/.config/clara-hook/remote.json` (addr + token), TCP `connect_timeout` 300 ms, HMAC handshake (`greet`), `down` marker file (30 s excuse after a slow failure).
- hook/src/setup.rs — `--setup` (token on stdin -> remote.json 0600), `--install/--uninstall` (merge Clara's hook entries in `~/.claude/settings.json`), `--check`. Non-Windows only.
- hook/src/statusline.rs — `--statusline`: sends `rate_limits` to the app (fire-and-forget), runs the user's previous status line (`statusline-previous.json` next to the exe) through `sh -c` / Git Bash with a 10 s budget.

##### src-tauri/ (the Tauri 2 app; Windows only)
- src/main.rs, build.rs — entry; plain `tauri_build::build()` (no app manifest, so every command is callable from every window).
- src/lib.rs — wiring (`run`, `Shared` = settings + PollGate), ~60 `#[tauri::command]`s, settings window creation, `save_settings`, secrets commands (`secret_present/set/clear`, `copy_secret`), `open_url`, `log_line`.
- src/claude_code.rs — named-pipe server `\\.\pipe\clara-hud-<sid>` (`start`), `handle()` shared with TCP, `Pending` map of permission requests (`mpsc` per request), ack/decision/decline replies, commands `claude_ack/decline/answer/answer_question/open_terminal/hooks_*`. Emits `claude-hook` events to the island window.
- src/remote.rs — TCP listener 47831 for a relay on another machine (modes off/ssh/tailnet), `trusted()` IP filter (loopback + 100.64.0.0/10), HMAC `admit()` handshake, token in Credential Manager (`remote-token`), commands `remote_status/new_token/setup/tailnet_address`.
- src/claude_hooks.rs — installs/removes Clara's entries (and the status line relay) in `%USERPROFILE%\.claude\settings.json` via `config_file`; copies `clara-hook.exe` to `%LOCALAPPDATA%\Clara\bin` (`ensure_relay`).
- src/config_file.rs — generic "careful write" of somebody else's JSON file: strict read, LCS diff preview, FNV-1a fingerprint, dated `.bak-` copy, temp + rename, keeps mode/symlink.
- src/link.rs — Clara server client (reqwest/rustls): `Session` (token from Credential Manager, https/http rule), poll loop (status + approvals + questions every 3 s), SSE events loop, chat stream, dictation upload, commands `link_*`, `approval_decide`, `questions_reply`, `chat_*`, `dictation_*`.
- src/secrets.rs — Windows Credential Manager through `keyring`; whitelist of 5 keys (`clara-token`, `remote-token`, `phone-token`, `phone-cert`, `phone-key`).
- src/settings.rs — `settings.json` in `%APPDATA%\Clara` (load with salvage per field, set-aside of corrupt files, temp + rename save).
- src/platform.rs — Win32: paths, `open_url` (rundll32), window styles, cursor, process snapshot / window lookup for "Open terminal", clipboard `copy_secret` (history/cloud excluded, cleared after 60 s).
- src/log.rs — append-only `%LOCALAPPDATA%\Clara\clara.log`, rotates at 1 MB.
- src/island.rs — island window geometry, display matching, 16 ms cursor poll thread (click-through decided in Rust), `PollGate`.
- src/desktop.rs — Mochi's own desktop window: geometry logic, flights (thread per flight), drag poll thread, saved spot.
- src/shortcuts.rs — global shortcuts through tauri-plugin-global-shortcut, AltGr clash check.
- src/microphone.rs — WebView2 `PermissionRequested` handler: microphone for the island, deny everything else everywhere.
- src/tray.rs, src/i18n.rs, src/session_window.rs — tray menu, en/fr table, process-tree -> window lookup per Claude session.
- src/phone_link/{mod,wire,hub,server,cert,interop}.rs — the phone link: TLS 1.2/1.3 listener (47821) with a self-signed P-256 cert pinned by hash in the pairing link, static pairing token in the `hello`, `Admission` (8 connections, 2 per address, 4 strangers), `Hub` (what each phone is told/may do: allow/deny with TTL and truncation guard, question answers, diffs), pure `wire` (parse/build, caps), `cert` (identity in Credential Manager). `interop.rs` is test-only.
- tauri.conf.json — CSP `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' ipc: http://ipc.localhost`, one window (`island`), NSIS currentUser, bundles `clara-hook.exe`. capabilities/default.json — windows island/settings/desktop get `core:default` + `autostart:default`.

##### How the pieces fit
Claude Code runs `clara-hook <Event>` (hook) -> pipe (Windows) or TCP+HMAC (server) -> `claude_code::handle` parses one JSON line, emits `claude-hook` to the island page; for `PermissionRequest` it registers an `mpsc` sender in `Pending`, waits 800 ms for `claude_ack`, then up to 108 s for `claude_answer` (island click) or the phone hub (`Host::answer`), writes the bare word back; the hook turns it into the documented JSON. The page talks to Rust only through commands; Rust owns the Clara bearer token (link.rs polls/streams/chats, emits `clara-*` events), settings, the relay installation in Claude Code's settings.json, and the phone/remote listeners. External deps: tauri 2.12, tokio 1.53, reqwest 0.12 (rustls), rustls/tokio-rustls 0.23/0.26 (ring), rcgen 0.13, keyring 3.6 (windows-native), webview2-com 0.39, hmac/sha2, getrandom, qrcode.

## TypeScript pages

Entry points (three Vite pages, one Tauri webview each; CSP `default-src 'self'; script-src 'self'; connect-src 'self' ipc:` in src-tauri/tauri.conf.json; capability `core:default` only):
- index.html + src/main.ts — island page: boots Rust (`Bridge.boot`), builds `Island`, chooses `DemoSource` or `ClaraSource` on the `link-config` event, wires the sink (status/event/approval/resolved/working/problem), tray, zoom, settings-changed, registers Claude Code and the phone publisher.
- settings.html + src/settings/*.ts — settings window (`ui.ts` shares controls and the `news` channels).
- desktop.html + src/desktop/main.ts — desktop Mochi window (canvas, pointer input, frame loop).
- vite.config.ts — three inputs, port 1420, esbuild minify.

src/core:
- bridge.ts — typed wrapper over Tauri `invoke`/`listen` (approval_decide, claude_*, dictation_send, phone_*, secrets, link_test…); no-op outside Tauri.
- state.ts — `AppState` singleton `State` (mode/view, approvals queue, events cap 30, claude stack, dictation, settings) + `Settings`/`DEFAULT_SETTINGS`.
- dictation.ts — pure dictation state machine, failure wording, `MAX_SECONDS = 295`.
- shortcuts.ts — shortcut table (twin of shortcuts.rs, tested), accelerator parsing, `islandKeyAction`.
- layout.ts, anim.ts, motion.ts, palette.ts, fonts.ts, sound.ts (WebAudio, 29 WAVs + synthesized notice), address.ts (`sendsTokenInClear`, twin of link.rs).

src/source:
- types.ts (`Approval`, `Source`, `Sink`…), clara-map.ts (pure mapping of Clara's JSON; `ANSWERS`, `askAnswers`), clara.ts (`ClaraSource`: listens to `clara-*` events; answers through `approval_decide` / `questions_reply`; sets `listed/answered/askListed/askSettled`), queue.ts (`queuePosition`), demo.ts.

src/island:
- island.ts (1077 lines): `Island` — DOM shell, geometry springs, frame loop, input, approval routing (`answerClaude`, `closeApproval`, `foldApproval`, `approvalKey`), notices, dictation host, desktop link.
- actions.ts (`createActions`), fsm.ts (hidden/petit/home/hello timers), shortcuts.ts (global + in-island keys), dictation.ts (getUserMedia + MediaRecorder lifecycle), desktop.ts (`DesktopLink`).

src/views:
- views.ts (868): header, overview, approval card, notice, question card, diff, turn-end, note, dictation card, quick settings.
- chat.ts, markdown.ts (DOM-only, textContent, http(s)-only links via `Bridge.openUrl`), ticker.ts, steps.ts, usage.ts, wardrobe.ts, pills.ts, icons.ts, dom.ts (`h()`, `tl()` relabel bindings).

src/claude:
- session.ts (`ClaudeCode`: hook events -> stack, `approvalTarget`, `askedQuestions`), diff.ts, plan.ts, link.ts (relay events -> cards, 110 s `cardTimers`), phone-map.ts / phone.ts (snapshot for the phone link, 120 ms debounce).

src/settings: main.ts, ui.ts, server.ts, claude.ts, phone.ts (QR through DOMParser), island.ts, dictation.ts, shortcuts.ts (key recorder). src/i18n: i18n.ts + strings.json.

tests/*.test.mjs: address, approval-queue, claude-session, clara-map (+ fixtures shared with Android), dictation, palette, phone-map, shortcuts. scripts/i18n-keys.mjs; scripts/test-clara/* skimmed.

Data flow: Rust `link.rs` polls Clara every 3 s and emits `clara-status/-approvals/-questions/-event`. `ClaraSource` maps them (clara-map.ts) into `State`. `State.notify()` marks the island dirty and the rAF loop calls `syncDom()` for the current view only. Claude Code hook events (`claude-hook`) are folded by `ClaudeCode.apply`; a PermissionRequest becomes an `Approval` with `.claude`. Claude answers go to the relay (`claude_answer*`), Clara's through `approval_decide` / `questions_reply`. Dictation records in the island webview and hands the bytes to Rust. Each window sends the whole `Settings` on every save and hears `settings-changed`.

External dependencies: `@tauri-apps/api`, Vite, TypeScript; no UI framework. The slice has zero innerHTML / insertAdjacentHTML / outerHTML / document.write / eval / new Function. The only parse of markup is `DOMParser(…, "image/svg+xml")` for the pairing QR that Rust's `qrcode` crate makes (src/settings/phone.ts:41).

## Android app

Paths are relative to `coucou_copy/android/app/src/main/`.

Manifest and build
- `AndroidManifest.xml`: exported = `MainActivity` (launcher + `clara://pair` VIEW link), `ShareActivity` (SEND text/plain), `TeamConfigActivity` (widget configure), `DictationAssistSettings`, `DictationInteractionService` (BIND_VOICE_INTERACTION), `GlanceTile` (BIND_QUICK_SETTINGS_TILE), 9 widget receivers (APPWIDGET_UPDATE only). Not exported: `LaunchActivity`, `DictationActivity`, `LinkService` (specialUse FGS), `DictationService` (microphone FGS), `KeepAliveReceiver`, `ActionReceiver`, `DictationSessionService`, `DictationRecognitionService`. `allowBackup=false`, backup/extraction rules exclude everything. No `networkSecurityConfig`; `debug/AndroidManifest.xml` adds `usesCleartextTraffic=true` and an exported `WidgetPreviewReceiver` (debug only). minSdk 30, targetSdk 35, applicationId `dev.clara.island`.
- `build.gradle.kts`: release = R8 minify + shrink, not debuggable, signing from env/gradle properties only; `verifyReleaseNoLogs` task fails CI if debug log tags survive in the dex. Deps: Compose BOM 2024.10.01, CameraX 1.3.4, zxing-core 3.5.3. No OkHttp, no coroutines in the link code.
- `proguard-rules.pro`: strips `android.util.Log` calls, no keep rules.

link/ (two parallel links merged by `LinkHub`)
- `link/ClaraLink.kt`: Clara's HTTP API directly. Threads `clara-poll` (status, approvals, questions every 3 s screen on / 20 s off), `clara-events` (SSE stream), `clara-worker` (single executor: decide, answer, models), one `clara-chat` thread per question. Implements `DesktopLink`.
- `link/ClaraApi.kt`: `ClaraEndpoint` (address + bearer token, `clean`, `cleanToken`), `ClaraFailure`, `SseReader`, `ClaraHttp` (HttpURLConnection: `call`, `upload` for dictation, `stream` for SSE).
- `link/ClaraMap.kt`: Clara JSON to app models (port of `src/source/clara-map.ts`): `approval`, `request` (cuts the summary at 500 characters and sets `truncated`), `ask`, `notice`, `session`.
- `link/LinkClient.kt`: the HUD "phone link": hello, newline JSON over TLS pinned to the desktop certificate (`PinnedTls`), ping every 20 s, reconnect with backoff, `DesktopLink`/`LinkListener` interfaces.
- `link/Pairing.kt`: `PairingPayload.parse` (`clara://pair?...` and `coucou://`), `PinnedTrustManager` (leaf SHA-256 equality), `PairingCodec`.
- `link/Protocol.kt`: wire messages and limits (`ApprovalRequest`, `QuestionRequest`, `SessionInfo`, caps, `Wire.encode/decodeServer`).
- `link/LinkHub.kt`: merges the two links (state = best of the two, owner map fingerprint to source, chat goes to Clara).
- `link/ApprovalBook.kt`: pending approvals with a 120 s TTL counted on the phone's clock.
- `link/RelayLink.kt`, `link/RelayCrypto.kt`, `link/WebSocket.kt`: optional relay for the HUD link: hand-written RFC 6455 client over `wss` (system trust + HTTPS hostname check), HKDF/HMAC handshake with the pairing key K, AES-256-GCM frames with strict counters. Kotlin twin of the Rust `relay_crypto.rs`.
- `link/Transport.kt` (LAN first then relay, `FallbackConnector`), `link/Discovery.kt` (mDNS address finder; every candidate is probed with the pinned certificate, no token sent), `link/Reconnect.kt`, `link/LinkHealth.kt`, `link/Diagnostics.kt` (LAN diagnostics and masked report), `link/DemoLink.kt` (offline demo), `link/DictationApi.kt` (`DictationClient`: WAV upload, settings, new conversation).

app/
- `app/AppModel.kt` (1057 lines): the one shared state object (Compose state, link listener, pairing, Clara setup, decisions, notices, overlay, discovery, battery hints). Everything link-side arrives on plain threads and is `main.post`ed.
- `app/SecureStore.kt`: pairing and Clara address+token in `SharedPreferences`, each blob AES-GCM under a non-exportable AndroidKeyStore key.
- `app/BiometricGate.kt`: `BiometricPrompt` with BIOMETRIC_STRONG or DEVICE_CREDENTIAL before every Allow and before sending an answer to a question (no CryptoObject).
- `app/Notifications.kt`: channels, ongoing link notification (public version without details), approval notification (label only, Deny broadcast, Allow through `LaunchActivity`), notices, dictation notifications; `ActionReceiver` handles Deny.
- `app/LaunchActivity.kt` (private trampoline; puts a request in `PendingLaunch` then opens `MainActivity`), `app/ShareActivity.kt` (text into the chat box, never sent), `app/LinkService.kt` (foreground service that calls `model.resume()`), `app/KeepAlive.kt` (inexact alarm every ~9 min in Doze + 15 s wake lock), `app/ScreenWatch.kt`, `app/NetworkWatch.kt`, `app/NsdDiscovery.kt`.
- Dictation: `app/DictationService.kt` (microphone FGS, `AudioRecord` on a `clara-dictation` thread, audio in a `PcmBuffer`, WAV upload), `app/DictationActivity.kt` (permission and notice screen), `app/DictationAssist.kt` (voice-interaction service, session, recognition stub, settings hop), `app/DictationHost.kt` (settings block, own thread per call).
- `app/ChatController.kt` + `app/ChatFile.kt` (chat history in `filesDir/chat-history.json`, plain text), `app/WidgetHub.kt` + 9 widgets + `GlanceTile`, `TextIds.kt`, `AppLanguage.kt`, stores for Team/Today widgets.

ui/ (Compose) and core/ (pure Kotlin)
- `ui/Sheets.kt` (`ApprovalSheet`, `QuestionSheet`, `BottomSheetHost`), `ui/ClaraUi.kt` (address+token sheet, notices), `ui/PairingScreen.kt`, `ui/PairConfirm.kt`, `ui/ScanScreen.kt` (CameraX + zxing), `ui/IslandOverlay.kt` (SYSTEM_ALERT_WINDOW pill), `ui/ChatScreen.kt`, `ui/SessionScreen.kt`, `ui/DiffSheet.kt`, `ui/SettingsScreens.kt`, etc.
- `core/SecureScreens.kt` (which screens get FLAG_SECURE), `core/SafeText.kt` (labels allowed on surfaces seen without a tap), `core/ApprovalSheetPlan.kt` (`canAllowHere = !truncated`), `core/PendingLaunch.kt`, `core/ShareDraft.kt`, `core/Dictation.kt` + `DictationPlan.kt` (limits, WAV header, `PcmBuffer`, `DictationMachine`, outcome decision), plus widget/data/tokens/settings logic.

Tests (`app/src/test/kotlin/...`, 86 files + `link/`, `mochi/` folders): many are source-reading guards (`DictationSourceTest`, `ReleaseBuildTest`, `SecureScreensTest`, `TeamWidgetSourceTest`, `KeepAliveSourceTest`) that regex the manifest and `.kt` files; `ClaraMapTest` reads `../../tests/fixtures/clara.json` shared with `tests/clara-map.test.mjs`; interop tests drive the real Rust phone link (`CLARA_HUD_INTEROP=1`). `src/test/resources/test-desktop.p12` is a throwaway certificate (the release test allows it).

Data flow. `AppModel.resume()` (from `MainActivity`, `LinkService`, `KeepAliveReceiver`) loads the Keystore blobs and builds up to two links in `LinkHub`: `LinkClient` to the HUD (TLS pinned to the desktop certificate, optional encrypted relay) and `ClaraLink` to Clara's server (bearer token, system TLS trust). Both report on plain threads to `SourceListener` then `AppModel` (`main.post`). An approval becomes an `ApprovalRequest`, a heads-up notification (label only), maybe the overlay pill, and the sheet in `MainActivity`. Allow always goes through `BiometricGate`; Deny does not. Clara's decision is a `POST /v1/approvals/<id>/decide` on the worker executor. Dictation: notification button or assistant gesture, then `DictationActivity` (only when something is missing), then `DictationService` (mic thread, memory buffer, POST `/v1/dictation?client=phone`), then a notification or the chat box. External dependencies: AndroidX/Compose/CameraX, zxing-core, org.json, JDK `HttpURLConnection` and `SSLSocket`, Android Keystore, NsdManager, BiometricPrompt.

Answer to the brief's question on long approval summaries. Clara's approvals (8,000 to 24,000 characters) are cut at 500 characters in `ClaraMap.request` (`ClaraMap.kt:101-109`) and marked `truncated`. `ApprovalSheetPlan.canAllowHere` (`!r.truncated`) then removes the Allow button from the sheet (`Sheets.kt`, `canAllow`), removes the Allow action from the notification (`Notifications.kt:283`), and `AppModel.decide` (`AppModel.kt:780-784`) refuses an Allow for it too. Deny always works. So the truncated tail is never approved from the phone; it fails closed. For summaries of 500 characters or fewer the whole text is on the phone but collapsed behind "Show exact command" (see AND-4 and the Unconfirmed section).


# Cross-cutting

## Clara API contract with the island, phone and Discord

##### Who talks to Clara, with which token, which label

| Client | Code | Token kind (FEATURES.md section 2) | `X-Clara-Client` sent | Dictation `?client=` |
|---|---|---|---|---|
| Island (Windows) | `link.rs` `Session::call`, `stream_events`, `chat_stream`, `post_audio`: only `bearer_auth` + `User-Agent: clara-hud/<ver>` | `script`, `approvals: all` | none | `island` (`link.rs:570`) |
| Android app | `ClaraApi.kt` `ClaraHttp.open/upload`: `Authorization`, `User-Agent: clara-phone/0.1`, `Accept`, `Content-Type` | `script`, `approvals: all` | none | `phone` (`DictationApi.kt:36`) |
| Discord bot | `clara_discord/api.py:20` | `discord` (default scope `safe`) | `discord` | `discord` (`bot.py:522`) |
| Web site | `web/src/lib/api.ts:14` | `web` (cookie + `X-Clara-Web: 1`) | `web` | web |
| `clara-chat`, `clara-admin`, `clara ops` | `cli/common.py:71`, `cli/chat.py:771`, `cli/admin.py:53`, `cli/ops.py:263` | `cli` / `console` | `cli` / `console` | `cli` |

The island and the phone never send the label, so on the server `client_label()` (`api/common.py:112`) falls back to `token.client`
= `script`. The bot and the web site send the label of their own token kind.

##### Route -> client (routes the three non-web clients call; every other route of `api.md` is web/CLI only)

| Route | Island | Android | Bot | Server (auth) |
|---|---|---|---|---|
| `GET /v1/admin/status` (poll every 3 s; Android 20 s with the screen off) | `link.rs:261` | `ClaraLink.kt:138` | `/status` command `bot.py:1164` | T |
| `GET /v1/auth/me` (Settings "test the connection") | `link.rs:362` | no | no | T |
| `GET /v1/approvals?status=pending` | `link.rs:275` | `ClaraLink.kt:181` | `bot.py:1074` (`limit=500`), `:1283` | T (rows filtered by token kind) |
| `POST /v1/approvals/{id}/decide` | `link.rs:380` (4 answers, see CTR-1) | `ClaraLink.kt:317` (allow_once/refuse_once) | `bot.py:197` (allow_once/refuse_once) | T:level |
| `GET /v1/questions` | `link.rs:279` | `ClaraLink.kt:202` | no | Q |
| `POST /v1/conversations/{c}/questions/{id}` | `link.rs:409` | `ClaraLink.kt:358` | no | Q |
| `GET /v1/events/stream` (SSE) | `link.rs:321` | `ClaraLink.kt:289` | `bot.py:784` (`read=60`) | T |
| `GET /v1/events?limit=8` | `link.rs:420` (once, at page start) | `ClaraLink.kt:277` (at every transition to connected) | no | T |
| `POST /v1/chat/stream` | `link.rs:524` | `ClaraLink.kt:432` | `bot.py:631` | T |
| `GET /v1/conversations/{c}/run` | no | no | `bot.py:629` (after a voice message) | T |
| `GET /v1/conversations/{c}/messages` | `link.rs:452` | no | no | T |
| `GET /v1/models` | `link.rs:428` | `ClaraLink.kt:392` | no | T |
| `PUT /v1/admin/models/default` | `link.rs:439` | no | no | T (NOSCOPE, API-1) |
| `POST /v1/dictation?client=` (raw audio body) | `link.rs:648` (webm/ogg/mp4/wav as recorded) | `DictationApi.kt:74` (WAV) | `bot.py:519` (`audio/ogg`) | T |
| `GET /v1/dictation/clients/{client}` | `link.rs:709` | `DictationApi.kt:81` | no | T |
| `POST /v1/dictation/clients/{client}/conversation` | `link.rs:716` | `DictationApi.kt:84` | no | T |
| `GET /v1/admin/settings` | no | no | `bot.py:491` (`dictation_max_bytes`, `dictation_max_seconds`) | T |
| `POST /v1/clients/heartbeat` | no | no | `bot.py:410,437` | T (writes the *label*, API-2) |
| `GET /v1/conversations/{c}`, `PATCH`, `POST /v1/conversations` | no | no | `bot.py:595,602,724,737,747,749` | T |
| `GET /v1/skills`, `GET /v1/packs`, `GET /v1/tasks`, `GET /v1/reminders` | no | no | `bot.py:726,735,1180,1199` | T |
| `GET /v1/workspace/file?raw=true` | no | no | `api.py:40` | T |
| `GET /v1/discord/sync`, `POST /v1/discord/report`, `GET /v1/discord/live` (SSE), `POST /v1/discord/event` | no | no | `mirror.py`, `bot.py:697` | B (label `discord`, API-2) |

Not called by any of the three: `POST /v1/events/ack`, `POST /v1/notifications`, `POST /v1/chat`, `POST /v1/turns/{id}/tool-results`,
`POST /v1/dictation/transcribe`, `POST /v1/approvals/{id}/grant`, everything under `/v1/modes`, `/v1/automations`, `/v1/memory`, ...

##### Data flow
Island: a Rust task polls status, pending approvals and questions every 3 s and keeps `GET /v1/events/stream` open; every chat question is one
`POST /v1/chat/stream`; the page (TS) only sees `clara-status|approvals|questions|event|chat` Tauri events (`clara-map.ts` maps them). The token
never leaves Rust (Credential Manager). Android: `ClaraLink` is the same job on plain threads (`HttpURLConnection`), mapped by `ClaraMap.kt`, shown
as one more `DesktopLink`/session next to the Claude Code sessions that come over the separate TLS phone link (`LinkClient` <-> Rust `phone_link/`,
newline JSON, pinned certificate). Discord bot: own process, `httpx`, `GET /v1/events/stream` for notices, `/v1/chat/stream` for dictated or
thread messages, plus the mirror routes. The Claude Code sessions, plan usage, diffs and Claude Code questions travel only on the phone link
(`wire.rs` <-> `Protocol.kt`); Clara's own requests and questions travel only on the HTTP API.
