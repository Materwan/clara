# HTTP API, auth and server core

Part: Clara server. Map of this slice: [codebase-map.md](../codebase-map.md).

## Findings

### API-1 [high] [security] Token, secret, settings, stop/update and console routes have no scope check: any token can make itself `all`
- Where: `src/clara/api/admin.py:49-55` (`create_token`), `:62-67` (`change_token`), `:70-77` (`revoke_token`), `:92-116` (secrets), `:131-138` (settings), `:145-147` (debug), `:159-161` (`POST /admin/command`), `:216-226` (stop, restart), `:262-267` (update); `src/clara/console.py:168-204` (`/tokens create|revoke|approvals`), `:207-228` (`/secrets`), `:617-650` (`/stop`, `/restart`, `/update`); `src/clara/api/models.py:48-134` (providers and model settings).
- What: `router = APIRouter(prefix="/v1", tags=["admin"])` has no dependency, and none of these handlers calls `settled_by_you`. `create_token` accepts `approvals: Literal["all","safe","none"] | None` from the body and `change_token` calls `tokens.set_approvals(name, body.approvals)` for any name, including the caller's own token. Every other "answer given in advance" is guarded with `settled_by_you` (modes, skills, event sources, feeds, workspace trust, dictation settings), and `console.py:239,389,443,671` guard four subcommands with `token.approvals != "all"`, but `/tokens` and `/secrets` are not among them, so `POST /v1/admin/command {"line": "/tokens approvals <name> all"}` is a second way in.
- Impact: a holder of the weakest token (the Discord bot's `safe` token, or a `script` token such as the island/phone one) sends `PATCH /v1/admin/tokens/<its own name> {"approvals":"all"}` and from then on answers destructive requests (`mail_send`), creates modes, trusts files, adds event sources and skills. All the scope guards, and the sentence in THREAT-MODEL "scripts may answer none / the Discord token cannot approve destructive actions", are void as soon as one token leaks. The same holder can unset/replace provider keys, stop or restart the server, and start an update.
- Fix: call `settled_by_you(request, ...)` at the top of the mutating admin routes (tokens create/patch/revoke, secrets set/unset, settings PUT, debug, command, stop, restart, update, providers/models PUT/PATCH) and add the same `token.approvals != "all"` guard in `console._tokens` (create, revoke, approvals), `_secrets`, `_stop`, `_restart`, `_update`. Smallest: one router-level dependency on the admin router for non-GET methods (keep `POST /v1/admin/discord/test` and `/v1/clients/heartbeat`, which sit outside the admin prefix or are client calls, as they are). Add a test that a `script` and a `safe` token get 403 on `PATCH /v1/admin/tokens/{name}`.

### API-2 [medium] [security] Authorization decisions use the client-supplied `X-Clara-Client` label instead of the token's own kind
- Where: `src/clara/api/common.py:112-114` (`client_label` accepts any of `CLIENTS` from the header for any token) and `src/clara/api/middleware.py:122-124`; used as authority at `common.py:98` (`may_answer_questions`: `self.client in FORM_CLIENTS`), `api/discord.py:25-27` (`_bot`: `caller(request).client != "discord"`), `agent/turn.py:439,452,471` (`request.client`) and through it `tools/base.py:287` -> `gate/grants.py:135` (`client != CLIENT` in `Grants.cover`), `api/events.py:45,77` + `events/store.py:55` (`for_client(label)`), `api/dictation.py:113` (`client` query parameter becomes the turn's client).
- What: `label if label in CLIENTS else token.client` - any token may claim `web` or `discord`. Other routes correctly use `token.client` (`gate.py::_seen_by`, `grants.arm`: `token.client != CLIENT`, `chat.py:251` `message_during_wait`; `tests/test_wait_messages.py:199` even tests that a bot token sending `X-Clara-Client: web` is refused there) and FEATURES.md says "web tokens and `script` tokens that may answer approvals" for the question routes, so the label-based checks contradict the documented rule.
- Impact: (1) a `script` token with `approvals: none` (or the Discord token) sends `X-Clara-Client: web`, is shown `GET /v1/questions` and may answer `ask_questions`, which its scope forbids. (2) While the owner's "Approve all next" grant is live (up to `approve_all_minutes`, 30 by default), a non-web token that chats into that conversation with label `web` has its `ask` calls auto-approved by `Grants.cover` (`client != "web"` is the only client test), so a token that "may answer none" rides the owner's answer in advance. (3) Any token can claim `discord` and use `/v1/discord/*` (the bot-only mirror routes, including `event` kind `edit`, which starts a turn with attacker text) and receives events targeted at `discord`; a `discord`-kind token claiming another label receives events kept from Discord (local-only approvals: `NOT_DISCORD` targets).
- Fix: use `token.client` for every decision (`may_answer_questions`, `_bot`, the `client` stored in `ChatRequest` for gate purposes, event filtering) and keep the header only as a display label, or make `client_label` return `token.client` unless the token is a `console`/`cli` token and the label is `cli`/`console`. In `dictate`, take `client` from the token, not the query.

### API-3 [medium] [security] Open SSE streams keep running after the token is revoked or the web session ends
- Where: `src/clara/api/events.py:31-66`, `api/admin.py:184-206` (live log), `api/discord.py:54-63`, `api/chat.py:209-225` (`follow_run`), `api/chat.py:169-199`; authentication happens once in `AuthMiddleware.__call__` (`middleware.py:110`) and nothing in the stream loops re-checks it.
- What: `tokens.py` says "Revoking takes effect at the next request", but a stream is one request that lasts until the client leaves; `Tokens.revoke` deletes the web sessions and sets `revoked_at`, `with_keepalive` ticks every 15 s, and no code looks at either.
- Impact: THREAT-MODEL names "revoke at once" as the answer to a stolen token or device. A thief who already has `GET /v1/events/stream` (approval summaries incl. mail subjects/recipients, notifications, alerts) or `GET /v1/admin/logs/stream` open keeps receiving events after the revoke until the connection drops; the same after a web session expires or after logout from another tab.
- Fix: in the keepalive branch of the SSE loops (or inside `with_keepalive` via a `still_valid()` callback) re-check `tokens.get(id).revoked_at` and, for cookie sessions, `web_sessions` and end the stream; or have `Tokens.revoke`/`WebSessions.end` cancel the registered streams (`Events._listeners` already tracks them).

### API-4 [medium] [perf] Attachment decoding and PDF/Word/Pillow work runs on the event loop (still present from 2026-10-21, api/chat.py:78)
- Where: `src/clara/api/chat.py:120-157` (`chat_request` is a plain function called from `async def chat_stream` (`:177`), `chat_once` (`:267`) and `dictation.py:113`); inside it `_files` (`:94-101`, base64 of up to ~34 MB) and `knowledge/attachments.py:prepare` (`:127`: `picture_frames` decodes up to 6 frames of a 30 MB GIF/WebP with `convert("RGBA")`, `ingest.extract` runs pypdf over up to `MAX_PDF_PAGES = 500` pages and python-docx style parsing).
- What: no `asyncio.to_thread`. The sibling route `POST /v1/documents/extract` is a plain `def` (threadpool) for exactly this work; the chat routes are not. The page cap (500) exists now, the pixel cap does not beyond Pillow's default `MAX_IMAGE_PIXELS` (no `Image.MAX_IMAGE_PIXELS` override anywhere).
- Impact: one chat message with an animated WebP of a few tens of MB, or a 500-page PDF, freezes every other request, every SSE stream and the due loops for seconds (and `DecompressionBombWarning`-sized frames cost hundreds of MB).
- Fix: `chat = await asyncio.to_thread(chat_request, body, request, wait)` (or only `_files`+`prepare`), as `projects.upload` already does for its work.

### API-5 [low] [security] The unauthenticated `POST /v1/auth/web-login` accepts a 16 MB body before the failure limiter looks at it
- Where: `src/clara/api/middleware.py:31,35-46,47` (`web-login` is in `OPEN_PATHS` and has no entry in `LIMITS`, so `DEFAULT_LIMIT = 16 * MEGABYTE`), `api/auth.py:215-229` (`limiter.check` runs inside the handler, after FastAPI parsed the body into `WebLogin`).
- What: a body over `max_length=200` or malformed JSON gives 422 before the handler runs; the limiter never sees it and counts nothing.
- Impact: any tailnet peer can send an unlimited number of 16 MB JSON bodies to a route that needs no credentials; each is read into memory and parsed on the event loop.
- Fix: add `(re.compile(r"^/v1/auth/web-login$"), 4096)` to `LIMITS`; consider a 1 MB default for the routes that carry small JSON (`DEFAULT_LIMIT` is 16 MB everywhere).

### API-6 [low] [security] Unauthenticated requests are written to the traffic log with an unbounded path, through an unbounded queue
- Where: `src/clara/api/middleware.py:197-250` (`TrafficMiddleware` is outermost, so 401 and 429 answers are recorded with `path=_route(scope["path"])`), `:112-113` (`record("auth_failure", path=path, address=address)` with `address` taken from the request header), `ops/traffic.py:55-65` (`json.dumps` on the loop, `self._queue.put`), `ops/traffic.py:42` (`queue.Queue()` has no `maxsize`).
- What: there is no length cap on `path` or `address`, no sampling, and blocked addresses (429) are still logged. The live log hub truncates at 4,000 characters, the file does not.
- Impact: a tailnet peer (or a local process) fills `logs/traffic-*.jsonl` (7 days kept) and the in-memory queue with requests that cost it nothing.
- Fix: cut `path` to ~200 and `address` to ~64 characters in `_route`/`record`, give the queue a `maxsize` (drop when full), and do not log requests answered 429 by the limiter.

### API-7 [low] [security] `FailureLimiter`: first `X-Forwarded-For` entry is believed, entries are never freed, and the scan is O(n) per failure on the event loop
- Where: `src/clara/auth/limiter.py:17-23` (`first = forwarded_for.split(",", 1)[0]`), `:55-74` (`fail`), called from `api/middleware.py:112` and `api/auth.py:227`.
- What: (a) the first element is the one a client can set when a proxy appends rather than overwrites (the THREAT-MODEL says what `tailscale serve` does with an inbound header "was not verified"; a trusted proxy's own entry is the last one). (b) The prune `if len(self._failures) > 10_000: ... if not value` only removes empty deques, but a deque becomes empty only for the same address's later failure (or when it blocks), so single-failure entries stay forever; `_blocked` entries are removed only by `check()` of the same address. (c) After 10,000 distinct addresses every failed request scans the whole dict. Measured with the real class: 10,000 more failures after the first 10,000 took 6.4 s (about 0.6 ms each and growing), and the dict never shrank.
- Impact: whoever can vary the address (a local process today; any tailnet peer if Tailscale appends) makes memory grow without end and slows every failed request on the event loop; spoofing the owner's tailnet address as the first entry also blocks the owner for 5 minutes.
- Fix: take the last entry of `X-Forwarded-For` (the one the trusted proxy added); prune expired `_failures`/`_blocked` entries by time (e.g. every N calls) instead of by emptiness; cap the table.

### API-8 [low] [security] Settings values that can carry credentials are returned verbatim to every token
- Where: `src/clara/ops/backups.py:70` (`"remote": self.s.settings.restic_repository`) via `api/admin.py:229-234` (`GET /v1/admin/backups`), `ops/status.py:83` (`GET /v1/admin/status`) and `console.py:41-60` (`/status`); `llm/providers.py:57` (`"host": self.host`) via `api/models.py:38-41` (`GET /v1/admin/providers`) and `console._provider`.
- What: `CLARA_RESTIC_REPOSITORY` accepts `rest:` URLs (FEATURES.md:2070) which commonly embed `user:password@`, and `CLARA_OLLAMA_HOSTS`/`CLARA_*_HOST` accept `http://user:pass@host`; `settings.py:364-374` only refuses env names that contain `_API_KEY|_PASSWORD|_SECRET`, not values. Those strings are shown to any token, including the Discord bot and scripts.
- Impact: only if the owner puts credentials in such a URL (the documented example is `sftp:`, which does not), but then a `script` token reads them, and the Admin page and the live status show them.
- Fix: mask the userinfo (`re.sub(r"//[^/@]*@", "//***@", value)`) in `describe()`, or refuse userinfo in `load_settings` with a message that points to `clara secrets set`.

### API-9 [low] [bug] `%00` in an unauthenticated path returns 500 and logs a traceback (still present from 2026-10-21, api/web.py:53)
- Where: `src/clara/api/web.py:305-307` (`candidate = (root / path).resolve()`).
- What: `Path.resolve()` raises `ValueError: lstat: embedded null character in path` (checked on Python 3.14; the same call on 3.12/3.13 raises too); nothing catches it, so the catch-all `crash` handler answers 500 and `log.exception` writes a full traceback (`common.py:76-79`). The route is reachable without credentials (`AuthMiddleware` lets every non-`/v1/` path through).
- Impact: a one-line unauthenticated request fills the log with tracebacks; also shown as an ERROR in the live log.
- Fix: `if "\x00" in path: return JSONResponse(404...)`, or wrap the `resolve()` in `try/except (ValueError, OSError)` and fall through to `index.html`.

### API-10 [low] [bug] Download file names with non-Latin-1 letters give a 500 (still present from 2026-10-21, workspace.py:61 and conversations.py:181), and the sanitiser is copied twice
- Where: `src/clara/api/workspace.py:90` and `src/clara/api/conversations.py:238` - `"".join(char if char.isalnum() or char in "._- " else "_" for char in ...)[:100]` placed in `Content-Disposition`.
- What: `str.isalnum()` is true for letters like `œ` or CJK; Starlette encodes headers as latin-1. Checked: `Response(..., headers={"Content-Disposition": 'attachment; filename="œuvre.txt"'})` raises `UnicodeEncodeError`.
- Impact: downloading `?raw=true` of a workspace file, or a conversation file, whose name has such a character fails with 500 and a traceback.
- Fix: one helper (`api/common.py`) that builds the header with `urllib.parse.quote`/`filename*=UTF-8''...` and an ASCII fallback; use it in both places.

### API-11 [low] [bug] Event cursors accept values the database cannot store, and `Last-Event-ID` can crash the handler
- Where: `src/clara/api/events.py:34-41` (`after: int | None = Query(None, ge=0)`, `last_event_id.isdigit()` then `int(...)`), `:81-88` (`Ack.id: int = Field(ge=0)`).
- What: `"²".isdigit()` is true and `int("²")` raises `ValueError` (checked), a header of more than 4,300 digits does the same, and any value above 2**63-1 makes sqlite raise `OverflowError: Python int too large to convert to SQLite INTEGER` (checked) inside the generator after the 200 status was sent (stream ends abnormally) or in `ack` (500). `acknowledge` keeps `MAX(last_event_id, new)`, so `ack` with `9e18` parks that token's cursor beyond every future event and nothing can lower it.
- Impact: a buggy or hostile (authenticated) client breaks its own event delivery for good, or gets 500s.
- Fix: `le=2**63 - 1` (better: `le=events.last_id()` for `ack`), `last_event_id.isascii() and last_event_id.isdecimal()`.

### API-12 [low] [bug] A crashed request bypasses the security-header, traffic and log middlewares and its traceback is logged twice
- Where: `src/clara/api/common.py:76-79` (`@app.exception_handler(Exception)`), `src/clara/app.py:472-475`, Starlette 1.8 `applications.py::build_middleware_stack` and `middleware/errors.py:174-186`.
- What: the generic-`Exception` handler is installed in `ServerErrorMiddleware`, which is outside all user middlewares and, after sending its response, re-raises (`raise exc`). So the JSON 500 carries none of `SECURITY_HEADERS`, `TrafficMiddleware` records `status=0` (its `watched` never saw a response start, so `traffic_text` classes the line as INFO instead of ERROR), and the traceback is written by `log.exception` and again by uvicorn.
- Impact: 500s are invisible as errors in the Admin Logs tab and the traffic files, each crash logs twice, and the error JSON lacks `nosniff`/`DENY`.
- Fix: convert exceptions inside the stack (a small outermost-inside middleware that catches `Exception`, logs once, and returns the 500 so the others see it), or drop the `log.exception` and let uvicorn log; set `status=500` in `TrafficMiddleware` when the app raised.

### API-13 [low] [bug] 404 and 405 raised by the router use `{"detail": ...}`, not the documented `{"error": {...}}`
- Where: `src/clara/api/common.py:58-66` registers the handler for `fastapi.HTTPException` only; `common.py:3` documents "Every error is {error: {code, message}}".
- What: the router raises Starlette's own `HTTPException` (the parent class), which FastAPI's default handler answers. Checked with the real `install_error_handlers`: `GET /v1/x` on a POST-only route gives `405 {"detail":"Method Not Allowed"}`, `POST /nope` gives `404 {"detail":"Not Found"}`.
- Impact: clients that read `error.message` (the web `api.ts`, the bot, the island) get no message for these.
- Fix: `from starlette.exceptions import HTTPException as StarletteHTTPException` and register the handler for that class (it also catches FastAPI's subclass).

### API-14 [low] [bug] asyncio primitives are resolved from threadpool threads (sync route handlers)
- Where: `src/clara/api/chat.py:295-304` (`def tool_results` -> `Agent.submit_results`, `agent/turn.py:339`: `pending.future.set_result`), `src/clara/api/forms.py:345-357` (`def reply_to_questions` -> `Questions.reply`, `connectors/asks.py:194-201`: `future.set_result`), and the routes that end in `DueLoop.wake()` (`asyncio.Event.set()`, `timekeeping/dueloop.py:35-36`): `api/time.py:207` `add_reminder`, `:224` `cancel_reminder`, `:350` `delete_task`, `:245` `cancel_deferred`, `api/automations.py:121` `add_automation`.
- What: `def` handlers run in a worker thread; `Future.set_result` and `Event.set` are not thread-safe. The authors know it: `change_automation`, `delete_automation`, `run_automation` are `async def` with the comment "async: it wakes the server's loop", and `Events._hand` uses `call_soon_threadsafe` for the same reason. It works in practice only because the worker's completion posts to the loop right after (`call_soon_threadsafe` by anyio); with `PYTHONASYNCIODEBUG=1` the calls raise `RuntimeError`. Two parallel replies to the same question or the same tool results also race on `done()` then `set_result` (the second gets `InvalidStateError` -> 500).
- Impact: latent; answers and wake-ups depend on an unrelated wake of the loop.
- Fix: make these handlers `async def` (they do no blocking work), or make `DueLoop.wake` use `loop.call_soon_threadsafe(self._wake.set)` once.

### API-15 [low] [bug] The event cursor is acknowledged when the chunk is handed to the socket, not when the client got it (still present from 2026-10-21, api/events.py:57)
- Where: `src/clara/api/events.py:55-64` (`yield sse(item, event_id)` then `s.events.acknowledge(...)`).
- What: the code after `yield` runs when Starlette asks for the next chunk, i.e. after the write call returned, not after delivery. For the Discord bot, which acts on the event after reading it, a crash between receipt and posting loses the event (cursor already moved).
- Impact: an approval push or reminder can be lost for the bot after a crash or reconnect.
- Fix: let the client confirm with `POST /v1/events/ack` after delivery (the route exists and no client calls it, see API-30) instead of acknowledging on write.

### API-16 [low] [bug] Deque check-then-pop from several threads (still present from 2026-10-21, api/events.py:93 and auth/limiter.py:55)
- Where: `src/clara/api/events.py:100-101` (`while _sent and _sent[0] < now - 60: _sent.popleft()` in the sync `notify`, run in the threadpool, module-global, then `len(_sent) >= ...` / `append`), `src/clara/auth/limiter.py:66-67` (`while failures and failures[0] <= ...: popleft()` called from the loop and from the threadpool `web_login`).
- What: two threads can both pass the `_sent[0]` test and one `popleft()` raises `IndexError` (500); the 10/min check and the append are also not atomic, so more than 10 can pass.
- Impact: rare 500s on `POST /v1/notifications`; the limit is soft.
- Fix: a `threading.Lock` around the block, or make the route `async def` (single thread).

### API-17 [low] [bug] Dictation reads the client's `auto_send` before the transcription and uses it after (up to `dictation_timeout`, 300 s)
- Where: `src/clara/api/dictation.py:84` (`settings = s.dictation.clients.get(client)`), `:95`, `:98` (`await _transcript(...)`), `:108` (`if not settings["auto_send"]`).
- What: the owner switching automatic sending off (the control the THREAT-MODEL relies on for a television or a stranger's voice) while a transcription is running does not apply to that request; it is sent.
- Impact: one message sent although automatic sending was just turned off.
- Fix: read `s.dictation.clients.get(client)` again after `_transcript` returns.

### API-18 [low] [bug] `GET /v1/events` filters by client after applying `limit`
- Where: `src/clara/api/events.py:77` (`[event for event in s.events.recent(limit, wanted) if event.for_client(who.client)]`).
- What: `recent` returns the newest `limit` events of every client, then the client's share is kept. If the newest 100 are all Discord-only notifications, a `cli` or `script` client gets an empty inbox.
- Impact: the "client's inbox" can be empty or short while older events for it exist.
- Fix: filter in SQL (`targets = '' OR instr('|'||targets||'|', '|web|')`) or loop until `limit` kept.

### API-19 [low] [bug] Lifespan start-up is not inside the `try/finally` (still present from 2026-10-21, app.py:264)
- Where: `src/clara/app.py:384-403` (tasks, `Upkeep.start()`, parts' `start()`, `first_models`, `ensure_system`, `events.publish`, `write_boot_record`, `notify("READY=1")` come before `try:` at `:403`).
- What: if `ensure_system` or `events.publish` raises, the `finally` that cancels the loops and stops `Upkeep`, Tailscale, the door, the Discord bot and the sandbox never runs.
- Impact: a failed start leaves Funnel mapping/door/bot running until the process dies (the process does exit, but the Tailscale mapping is only removed by `stop()`).
- Fix: move the `try:` above `tasks = [...]` (initialise `tasks`/`upkeep` first).

### API-20 [low] [bug] Without `CLARA_TIMEZONE` and without a readable zone link, every wall-clock time silently uses UTC (still present from 2026-10-21, timeutil.py:81)
- Where: `src/clara/timeutil.py:63-81` (`system_zone_name` ends with `return "UTC"`), `src/clara/settings.py:358` (`r.text("CLARA_TIMEZONE", "") or system_zone_name()`).
- What: no warning, no alert.
- Impact: reminders and cron automations fire at the wrong hour on a machine whose `/etc/localtime` is a copy and which has no `/etc/timezone`.
- Fix: log a warning (or add the `default_mode_file`-style alert) when the fallback is taken.

### API-21 [low] [bug] Unknown `CLARA_*` variables are ignored silently, and `_TOKEN` is not in the secret-name guard
- Where: `src/clara/settings.py:364-374` (only names containing `_API_KEY|_PASSWORD|_SECRET` are refused; every other unknown `CLARA_*` name is never looked at), `:343-547`.
- What: a typo such as `CLARA_TAILSCAL=off` or `CLARA_EVENT=on` leaves the default; `CLARA_GITHUB_TOKEN=...` is accepted in the file, unused.
- Impact: a mistyped security setting is not reported although the docstring promises "checked strictly"; a token pasted in `.env` is neither refused nor used.
- Fix: after parsing, report every `CLARA_*` name that is not read (keep a set of names read by `_Reader`), and add `_TOKEN` to the refused words.

### API-22 [low] [perf] Repeated work on hot paths
- Where: `src/clara/app.py:187` (`debug_until` lambda calls `runtime.get("debug_until")` twice, each a SELECT) used by `ops/traffic.py` `TrafficLog.debugging`, which `TrafficMiddleware` (`middleware.py:244`) evaluates for every authenticated request and `traffic.content` again; `src/clara/api/forms.py:261-268` (`_form` -> `conversation_forms` -> `read_back(calls=True)` for every QCM answer/skip/retry), `src/clara/api/conversations.py:161-188` (`messages` always reads back with `calls=True` even when `calls=false`, no pagination, builds `later` per form message: O(forms x messages)); cookie auth costs `web_sessions` SELECT + `tokens` SELECT (+ UPDATE every 5/1 min) on the loop (`auth/web.py:50-62`).
- What: per-request SQL that a 1-entry cache would remove (`debug_until` changes only through `set_debug`), and whole-conversation reads per click.
- Impact: small per call, but all of it is under the global DB lock and on the event loop.
- Fix: cache `debug_until` in `RuntimeSettings`/`TrafficLog` and invalidate in `set_debug`; read the conversation once per panel request; add `limit`/`before` to `messages`.

### API-23 [low] [duplicate] Console and API disagree on which secrets may be set
- Where: `src/clara/console.py:207-228` (`_secrets set`: refuses `KNOWN_SECRETS` misses and `LOGIN_SECRETS` only) vs `src/clara/api/admin.py:92-104` (refuses `name in CONNECTION_TOKENS`, a set that includes the four refresh/login tokens).
- What: `POST /v1/admin/command {"line": "/secrets set google_refresh_token X"}` writes a connection token that the API route refuses, without the connection row, folder creation or revocation of the old token that `connections.py` does. The self-revoke message is also duplicated (`console.py:182`, `api/admin.py:73`), as are token create/list/revoke and unset-event-source-secret checks (`console.py:213`, `admin.py:110-113`).
- Fix: one function in `secrets` (e.g. `settable(name)`) used by both.

### API-24 [low] [duplicate] The default model, side-jobs model, fallbacks and providers are set through three paths with different validation
- Where: `PUT /v1/admin/settings/{key}` (`api/admin.py:131-138`, `runtime.KNOBS` check only: syntax of `provider:model`), `PUT /v1/admin/models/default|upkeep|fallbacks` and `PUT /v1/admin/providers/{id}` (`api/models.py:14-23,48-56,101-134`: also `providers.get` + `usable` + `forget_backends`), console `/model`, `/fallbacks`, `/upkeep`, `/provider` (`console.py:73-165`, its own copies of the `split_ref`/`usable` checks).
- What: `providers_enabled` and `default_model` can be set through the generic route to a provider that has no key or does not exist, and `providers_enabled` through it skips `providers.forget_backends` that `set_enabled` calls and `set_enabled` refuses a provider without a key (`llm/providers.py:231-240`).
- Fix: refuse these keys in the generic route (`if key in (...)`: use the dedicated routes), as is already done for `debug_until` and `sandbox_image`, and call one shared validator from console and API.

### API-25 [low] [duplicate] The SSE keepalive loop is written five times
- Where: `src/clara/api/chat.py:160-166` (`_followed`) and `:190-197`, `api/events.py:55-64`, `api/admin.py:201-206`, `api/discord.py:59-63` (this one, unlike the others, has no `aclosing`).
- What: `async for event in with_keepalive(...): yield ": keepalive\n\n" if event is None else sse(...)`.
- Fix: a `keepalive_lines(events, id_of=None)` helper in `common.py`.

### API-26 [low] [duplicate] Scope guard and address computation re-implemented
- Where: `api/workspace.py:45-55` (`_settled_by_you` plus an inline `token.approvals == "all"` in `_yours`) duplicate `api/modes.py:44-49` `settled_by_you`; `console.py:239,389,443,671` inline the same comparison four times; the client address is computed in `api/middleware.py:103-104` and again in `api/auth.py:218`.
- Fix: one `caller.is_owner` property and one `Caller.address`; use them everywhere.

### API-27 [low] [duplicate] HTTP status picked by matching the text of an error message
- Where: `api/gate.py:173-175` (`403 if "may not answer" in message else 422 if "cannot be allowed" in message else 404`), `api/workspace.py:35`, `api/automations.py:38,180` (`startswith("No automation")`), `api/memory.py:299,374`, `api/time.py:347` (`"No task" in str(error)`).
- What: rewording an exception message silently changes the status (anything unmatched in `decide` becomes 404). Other domains already carry a status (`SourceError.status`, `SkillError.status`, `FeedsError.status`).
- Fix: give `ApprovalError`, `TaskError`, `AutomationError`, `FactError`, `WorkspaceError` a `status` (or subclasses `NotFound`) like the others.

### API-28 [low] [duplicate] The list of client names exists in four places
- Where: `auth/tokens.py:25` `CLIENTS`, `events/store.py:40` `TARGETS` (same five names), `api/admin.py:45` `Literal["web", "cli", "console", "discord", "script"]`, `connectors/forms.py:32` `CLIENTS = ("web",)` (named `FORM_CLIENTS` in `api/common.py`/`agent/turn.py`), and `dictation/clients.py:18` `Client` (a different set).
- Fix: derive `TARGETS` and the `Literal` from `auth.CLIENTS` (`Literal[CLIENTS]` works as `Literal[ANSWERS]` does in `api/gate.py:156`).

### API-29 [low] [duplicate] "Forms and their answers in a conversation" is built twice
- Where: `src/clara/api/conversations.py:166-171` and `src/clara/api/forms.py:245-258` (`forms_in([{"function": call} ...])`, `later = [... role == "user" ...]`, `with_answers(...)`).
- Fix: call `forms.conversation_forms` (or a shared function in `connectors/forms.py`) from `messages`.

### API-30 [low] [dead] Unused code in the slice
- `POST /v1/events/ack` (`api/events.py:85-88`), `POST /v1/dictation/transcribe` (`api/dictation.py:69-72`) and `GET /v1/workspace/provenance` (`api/workspace.py:193-196`) are called by no shipped client (web, terminal, Discord bot, island, phone: grep of `web/src`, `src/clara_discord`, `src/clara/cli`, `coucou_copy` found nothing; only tests and FEATURES.md). They are documented, so this is a decision for the owner; note `events/ack` is the natural fix for API-15.
- `Settings.google_project_number` (`settings.py:140,516`): read by nothing but two tests ("unused ... removed in the next release" in its own comment).
- `RuntimeSettings.reset` (`runtime.py:270`): used only by two tests.
- `"/health"` in `OPEN_PATHS` (`middleware.py:47`): never reached, `/health` does not start with `/v1/`.

## Unconfirmed

- Whether `tailscale serve` overwrites or appends an inbound `X-Forwarded-For` (decides how bad API-7(a) is). It would be confirmed by sending a request through the real `serve` URL with a forged header and printing what reaches `client_address`. The THREAT-MODEL already lists it as not verified.
- API-14: whether the thread-unsafe resolution ever delays an answer. It would be confirmed by running one `reply_to_questions` call with `PYTHONASYNCIODEBUG=1` (expect `RuntimeError: Non-thread-safe operation`) and by timing the wake-up with the loop otherwise idle.
- `BodyLimitMiddleware` answers 413 from a declared `Content-Length` without reading the body. Whether uvicorn then keeps the connection or closes it, and what the next request on a kept connection sees, needs a live server to check.
- `api/discord.py:59-63` `lines()` has no `aclosing` around `with_keepalive(events)`: after a disconnect that cancels the consumer while the generator is suspended at a `yield`, the pending task waits for the garbage collector's async-generator finalizer. A leaked `Live` listener would show as `mirror.live.listeners` not returning to 0 after a bot disconnect.
- `Discord` mirror `report` payloads (`api/discord.py:36-51`: lists of free dicts up to 2,000 items) are passed to `mirror.report` with no schema; whether it stores them verbatim was not read (mirror slice).

## Not covered

- `ops/*` (door listener, tailscale, traffic writer details, lifecycle, upkeep, updater, status), `events/` beyond `listen`/`publish`, `gate/` internals (only the parts the routes call), `workspace/`, `knowledge/`, `connectors/`, `mirror/`, `agent/` (read only where a route hands over to it): other reviewers' slices.
- The web client and the island/phone clients (only grepped for route usage and for `X-Clara-Client`).
- Nothing was run against a server, and the test suite was not run; no `.dev/` or `.env` file was opened.
