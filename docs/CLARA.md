# Clara developer guide

Clara is a personal AI agent for one owner. A Linux service holds the owner's conversations,
files, memory, credentials, permissions and scheduled work. A language model proposes steps.
Clara decides which tools the model can see, checks each proposed action, executes permitted
calls and records outcomes. The owner can start work on one device, answer a request on another
and arrange work that runs with every client closed.

**Version covered** — Clara v1.9.1 (checkout `1f1ef9d`, only TODO changes since the tag) and
the private Windows and Android companion repository at `d541654`. App source paths below
are relative to that separate repository. The guide describes implemented behavior and shipped
defaults. A particular installation can have different modes, models, accounts, retention and
optional services. No live account or deployed configuration is assumed.

| If you are building… | Start here |
| --- | --- |
| A client | [System boundaries](#system-boundaries), [HTTP and streaming](#http-and-streaming), [Client behavior](#client-behavior) |
| A model or tool integration | [Turn execution](#turn-execution), [Permissions](#permissions), [Connections](#connections) |
| A feature that stores information | [Context and persistence](#context-and-persistence), [Operations](#operations) |
| A background workflow | [Work over time](#work-over-time), [Event sources](#event-sources) |
| A change spanning components | [Worked traces](#worked-traces), [Development and verification](#development-and-verification) |

## System boundaries

```text
Owner's browser, terminal, console, scripts, Windows and Android
                 │ HTTPS over Tailscale, per-client credentials
                 ▼
           Tailscale Serve ──► Clara HTTP API on loopback
                                  │
Discord ◄──► clara-discord ◄──────┤ ordinary authenticated API client
                                  ▼
                         Services in clara-server
                          ├── conversation turn ◄──► model providers
                          ├── toolbox → gate → implementation → result
                          ├── due loops, watchers, approvals, client events
                          ├── SQLite, workspace Git repository, optional vault
                          └── connectors, Podman jobs, dictation workers

External sender ──► optional events listener ──► automation ingestion
Owner's scripts ──► same event route on private API ──► ingestion

Claude Code ──► hook relay ──► Windows companion ◄──► paired Android
                               independent of Clara's HTTP API
```

The main application binds to `127.0.0.1` (default port 8765). In a normal deployment,
Tailscale Serve provides private HTTPS. The optional public event listener has one route
and separate authentication. The Discord bot opens its own connection to Discord. Hosted
models, search, connected accounts, a vault remote and remote backups each create a separate
outbound data path. A private application address alone says little about where a particular
message will go.

There is one owner and one database per instance. Tokens identify clients of that owner.
Projects organize context. Neither a project nor a token creates a tenant or a separate
user's private storage. There is no shared-account model, public chat endpoint, billing
system, general host shell or arbitrary server plug-in loader.

### Process and code map

Paths in this table are under [src/clara](../src/clara/) except for the bot.

| Component | Responsibility and entry points |
| --- | --- |
| Launcher | `ops/launcher.py` runs the selected release under systemd and handles restart, update and rollback. |
| Composition | [app.py](../src/clara/app.py) builds one [Services](../src/clara/services.py) object. `build_services` constructs core stores, gate, providers, agent and toolbox. `wire` connects interdependent services. `extend` installs workspace, connectors, vault, packs and their loader, automations, dictation and operations. Optional services can be absent. |
| Transport | `api/` contains FastAPI routers, request models, middleware, error mapping and server-sent event (SSE) serialization. `api/door.py` restricts the second listener. |
| Reasoning | `agent/turn.py` coordinates a turn; `turn_prompt.py` builds and fits its prompt, `turn_tools.py` runs a round, `turn_waits.py` waits (approvals, client tools, questions) and `turn_types.py` holds what they share. `prompt.py`, `compaction.py`, `reader.py`, `runs.py`, `goals.py` and `subagents.py` handle context, isolation and longer work. `llm/` handles provider protocols and routing. |
| Execution | `tools/base.py` defines tools and dispatch; each tool module sits next to its domain (`memory/tools.py`, `knowledge/tools.py`, ...). `packs/registry.py` groups capabilities. `gate/` describes actions, resolves modes, holds requests, tracks grants and audits decisions. |
| Data | `db/` owns SQLite and migrations. `memory/` holds conversations and facts. `knowledge/` handles documents and projects. `workspace/` manages paths, Git and containers. `secrets/` holds encrypted values. |
| Background work | `timekeeping/` owns time-driven operations. `automations/` evaluates triggers and runs work. `connectors/` talks to services and watches sources. `events/` delivers news to clients. |
| Discord | [src/clara_discord](../src/clara_discord/) runs separately. `bot.py` is the client and start-up, `cards.py` approval cards, `delivery.py` events and channel tidying, `commands.py` slash commands. Server-side `mirror/` supports conversation synchronization. |

## HTTP and streaming

### Identity and scope

Give each process its own revocable token. A non-browser client sends
`Authorization: Bearer <client-token>`. The server derives the client kind from the token
and ignores a claimed `X-Clara-Client`. A web sign-in requires a `web` token and establishes
a cookie session with the `X-Clara-Web` request header. The server stores token hashes and
last-use information. Revocation takes effect without a restart.

| Token kind | Default approval scope | Typical caller |
| --- | --- | --- |
| `web` | `all` | Browser session |
| `cli` | `all` | `clara-chat` |
| `console` | `all` | `clara-admin` |
| `discord` | `safe` | Private bot |
| `script` | `none` | Integrations, Windows island, Android phone |

`none` cannot settle approvals. `safe` excludes destructive actions. `all` also permits
sensitive administrative changes, including tokens, secrets, models, modes and process control.
**A companion token with `all` carries administrative authority.** Approval scope does not
describe everything a token can read or constrain every tool that a mode automatically permits.
Check each route's authorization separately. Give the two companion apps distinct tokens so
they have independent event cursors and can be revoked independently.

Use `GET /health` for unauthenticated liveness, `GET /v1/auth/me` to verify identity,
`GET /v1/admin/status` for operating state, `GET /v1/models` for model choices,
`GET /v1/packs` for availability and `GET /v1/connections` for account state.
The generated OpenAPI schema and interactive API docs require debug mode.
[FEATURES §15](../FEATURES.md#15-http-api) indexes individual routes.

### One conversation, three different streams of work

1. **Turn output.** Send JSON to `POST /v1/chat/stream` and parse SSE. The following
   request starts a server-owned answer. Omit `conversation` for a new conversation and
   reuse the returned ID on the next turn.

   ```json
   {
     "message": "List the open tasks due this week and group them by day.",
     "timezone": "Europe/Paris",
     "keep_running": true
   }
   ```

   Capture the conversation from `turn`. Append `token` text. Handle tool progress
   (`tool_start`, `tool`), files (`present`), `approval`, questions, usage, warnings and
   retry events separately. `wait` indicates a pause and `waiting` lists outstanding
   approvals or delegated work. A `done` completes the answer. Compaction may follow.
   Handle an in-stream `error` even after HTTP 200. For a single JSON result,
   `POST /v1/chat` returns the completed answer without waiting for approvals.

2. **An active kept run.** With `keep_running`, losing the stream leaves the server working.
   `GET /v1/conversations/{id}/run` replays from `resume`, then follows live output.
   Rebuild the in-progress message on replay to avoid duplicate text. Only one kept answer
   can run per conversation. A second ordinary request conflicts (409). A web client may
   send an interjection to `POST /v1/conversations/{id}/run/messages` during supported
   waits. `DELETE /v1/conversations/{id}/run` stops the answer. With ordinary streaming,
   disconnecting stops it. Partial output is retained as interrupted. Completed side effects
   survive a stop. Client-executed tools require a live client and exclude `keep_running`
   (422). Only the initiating token can return results to `POST /v1/turns/{id}/tool-results`.

3. **Client inbox.** Independently open `GET /v1/events/stream` for server state, reminders,
   notifications, approvals, alerts and run results. The first connection starts at the
   current position. Reconnection uses the token's cursor or an explicit `after` or
   `Last-Event-ID`. Ask for `?ack=client` and call `POST /v1/events/ack` with `{"id": …}`
   after showing each event: the cursor then moves only when you say so. Without it the
   server advances the cursor as it streams, and an event lost on the way is not sent again.
   Ignore keepalive comments, deduplicate by event ID and use `GET /v1/events` for recent
   history. Polling clients can acknowledge through `POST /v1/events/ack`. This delivery stream
   is distinct from the incoming automation events described [below](#event-sources).

HTTP failures normally use `{"error":{"code":"…","message":"…"}}`. Distinguish invalid
authentication (401), insufficient authority (403), unavailable or hidden resources (404),
state conflicts (409), oversized bodies (413), validation errors (422), throttling (429)
and service failures (5xx). After a lost response, inspect the run, history or pending
request before repeating a change. A second chat submission can start new work.

## Turn execution

[Agent.turn](../src/clara/agent/turn.py) is the common path for conversations and model-driven
background work. `Agent.answer` consumes it to completion. A notification-only automation,
a due booked call and transcription alone can operate without a conversational model turn.

1. Resolve the conversation, project, model, privacy flags and mode. A normal chat records
   the question before calling the model. Edits and retries preserve earlier versions.
   Conversations can be named, pinned, archived, forked or continued from another client.
2. Build the prompt from the persona, applicable instructions and facts, project context,
   conversation summary, recent exchanges, attachments and available tools. A conversation's
   plan and active skills can add context. A model sees only the selected context at that step.
3. Ask the chosen model. It can produce text and request tools. The toolbox checks availability,
   describes the proposed action and asks the gate. Tool results, refusals and failures return
   to the model. An unavailable tool cannot be invoked just by naming it.
4. Continue with the results. Approval requests and sub-agents can remain pending while
   independent work proceeds. Outcomes re-enter the conversation as background updates.
   Persist the answer, usage and relevant events. Later title generation and compaction
   can use a separate model.

### Models and budgets

| Function | Selection and limits |
| --- | --- |
| Inference | Local Ollama hosts, including another owner-controlled machine, or enabled Ollama Cloud, Gemini, DeepSeek, Mistral and OpenCode Go providers. A reference is `provider:model`. The catalogue tracks tool, image, reasoning and context capabilities. A listed upstream model may use an unsupported protocol. |
| Selection | Set a default and optionally override it per conversation. `upkeep_model` handles work such as titles, summaries and reminder wording. `reader_model` selects isolated reading and otherwise follows upkeep. |
| Fallback | Eligible failures before output can try the ordered fallback list within the remaining budget. A fallback needs sufficient context. A local model never falls back to a hosted one. Once output begins, Clara does not silently restart on a different provider. |
| Turn budget | Defaults are 900 seconds of model time, 300 seconds to first output, 120 seconds of subsequent silence and 20 tool rounds. Approval waits do not consume model time. At the round limit Clara requests a final answer without tools and emits a warning. |
| Context | A message alone may use at most half the model window. Older tool results can be shortened, older exchanges summarized and turns omitted with a warning. Oversized input can still fail. Summarized originals are purgeable by configuration. |
| Accounting | Usage records include provider, model, job kind, token counts, timing and outcome. They omit prompt text. A single user request can incur many model calls. Time and turn limits provide no monetary cap. |

A hosted model can receive instructions, facts, extracts, tool results and images included
in its prompt. Separate calls for reading, judging and upkeep matter when tracing data
exposure. See [provider behavior](PROVIDERS.md) and [the data map](DATA-MAP.md).

### Plans, goals, skills and delegation

| Mechanism | State and behavior |
| --- | --- |
| Plan | The Plan pack gives Clara a conversation checklist of up to 30 steps with notes and `todo`, `doing`, `done` or `dropped` states. A plan neither schedules reminders nor determines goal completion. |
| Goal | `/goal <condition>` repeats work in a normal or project conversation. A separate tool-free judge reads the condition, reply and bounded tool evidence and returns `MET`, `NOT_YET` or `IMPOSSIBLE`. The model is fixed at creation. Defaults are 10 turns and 15 minutes of model time including judging. Unclear judgments, failures or exhausted limits can pause it. `/goal`, `/goal resume` and `/goal clear` inspect, resume and stop it. A judge can be wrong and cannot grant permission. |
| Skill | Reusable owner-supplied instructions in `SKILL.md`, optionally bundled with files in a ZIP. Preview before import. Skills can be global or project-restricted. A slash command expands into conversation instructions. In chat, `skill_run` can invoke eligible skills unless model invocation is disabled. A required pack may need approval. Executing bundled code still requires `ws_run`. |
| Sub-agent | `delegate` starts or retasks a child conversation with the parent's initial mode, packs, model setting, project and privacy flags. The parent can continue, then resume on the report. Reports count as outside text. Defaults allow five concurrent children per conversation, three levels of delegation and 20,000 characters per report. Stopping the parent stops its active children. A model-requested stop during a supported wait asks for approval. |
| Clarification | `ask` asks one to four structured questions with choices or free text (or puts one call to accept, as an approval request) in web and eligible script clients. Fetch pending questions from `GET /v1/questions` and answer at `POST /v1/conversations/{id}/questions/{ask_id}`. The first answer wins. Dismissal is a decline. This exchange cannot authorize a tool. |
| Quiz | The web-only QCM pack supports up to 20 single-choice, multiple-choice or free-text questions, optional marking keys, hints and explanations. Answers reach the conversation individually. The server stores attempts, progress and scores. |

## Permissions

Four separate questions explain most unexpected results.

1. **Is the capability installed and connected?** A missing provider key, repository,
   mailbox, vault or sandbox can remove a tool from consideration.
2. **Is it available here?** Client, conversation, pack, privacy and run type affect the
   offered tools. A new plain chat enables Web search by default. A project can supply
   starting packs. The conversation keeps its selection across clients. Clara can load
   eligible packs listed by its mode in a chat. Automation runs start with their mode's
   packs only. Core tools can exist outside packs.
3. **May this action run?** A tool describes its class, level, targets and summary before
   execution. The gate can approve, ask or refuse. A refusal creates no approval request.
   An approval is permission to attempt the operation. The remote service can still fail.
4. **Who can answer an ask?** A client needs a request it can see and sufficient approval
   scope. A destructive request can be invisible or unanswerable on a restricted device.

### Resolution order

[The gate](../src/clara/gate/engine.py) first rejects invalid workspace targets, including
escapes and Git metadata. Local-only restrictions and chat-only rules apply next. A mode
cannot relax these checks. [Mode resolution](../src/clara/gate/modes.py) uses the explicit
conversation mode, then its automation's, then its project's, then the default. Missing
rules in the resolved custom mode fall back directly to the default.

A rule can match tool, class and target. More fields win, then longer literal target,
then longer literal tool, then the stricter verdict. A target-specific permission must
cover every target, including every email recipient. A custom mode's rules for a packed
tool count only when that mode lists the pack. Manually enabling a pack in chat can
therefore expose a tool whose actions still follow the default rules.

The final outbound check can require review of suspected secrets or private text repeated
in a search query. This heuristic can miss paraphrases or encoded text. Clara has no
model tool to edit modes, grant permission or retrieve credential values.

### Shipped decisions

These are the action classes in [deploy/default-mode.toml](../deploy/default-mode.toml).
They apply to model tool calls. An owner making a direct administration request follows
the route's own checks. An existing installation can retain its own default file.

| Ordinary verdict | Action classes | Effect after untrusted input |
| --- | --- | --- |
| Approve | `read`, `memory`, `ws_write`, `ws_destroy`, `run`, `github_read`, `drive_read`, `drive_restore`, `mail_read`, `mail_restore`, `school_read`, `school_save`, `web_search`, `fetch_trusted`, `folder_read`, `pack_load` | Same, subject to the outbound check |
| Approve | `vault_write`, `vault_destroy`, `fetch_other`, `skill_run` | Ask |
| Ask | `drive_write`, `mail_draft`, `mail_label`, `mail_trash`, `mail_mark`, `deferred`, `feed_follow`, `folder_sensitive`, `skill_pack`, `subagent_stop` | Ask |
| Refuse | `run_network`, `github_write`, `drive_trash`, `mail_send`, `mail_label_delete`, `discord`, `automation`, `discord_forget` | Refuse |

For example, the shipped policy allows an undoable workspace deletion, asks before
creating a Drive file and refuses a GitHub commit or Gmail send. Changing a connector's
credentials does not change those decisions. The default file loads at startup. A missing
file falls back to built-in rules and raises an alert. Invalid configuration stops startup.

### Untrusted input and approvals

Clara calls a conversation **tainted** after it consumes certain outside content. The
flag persists across turns and summaries. Examples include web, mail, GitHub, Drive,
browser-folder results, marked workspace files, delegated reports and conversation
dictation. A mode can specify a stricter verdict for that state. A direct school read
is an exception. A school event starting an automation still taints the run.

By default a separate reader model with no tools or memory processes web pages, mail,
supported attachments, quarantined files and certain search results. The main conversation
receives a checked, bounded report. On failure it can receive a list without summaries
or a document error. GitHub, Drive and browser-folder text can reach the main model
directly. A reader report remains fallible and does not clear the flag. Turning off
the reader changes what reaches the main model.

An ask freezes the proposed action. Inspect the full request, especially recipients,
command, destination and body. Fetch `GET /v1/approvals?status=pending`, then send
`{"answer":"allow_once"}` or `{"answer":"refuse_once"}` to
`POST /v1/approvals/{id}/decide`. Eligible browser-folder requests also accept
`allow_conversation`. A 409 means another decision already won. Re-read state on a
conflict. A grant for subsequent calls is a separate web operation, scoped to one tool
in one conversation, normally 30 minutes. It cannot override a refusal or the secret
check and excludes feed follows, skill pack activation and stopping a sub-agent.

A streamed turn can wait up to one hour by default after its answer. The approval
itself normally expires after 24 hours. An unattended turn leaves requests pending
without blocking. A held request resumes its owning turn. Once released, the approval
service can execute the approved call and send a follow-up. These are mutually exclusive
execution paths. An interrupted action can have an uncertain external result. Inspect
the remote state before retrying.

## Context and persistence

| Object | Scope, retrieval and lifetime |
| --- | --- |
| Conversation | SQLite messages, versions, summaries and references to files. History search uses SQLite FTS5 with dated excerpts. Archiving organizes retained history. Deleting a chat cannot recall mail or undo a remote commit. |
| Fact | Up to 300 characters with category, source, pin, dates and optional expiration. Pinned and recent facts enter a budgeted prompt. `recall_facts` searches for others. A replacement keeps the earlier fact as superseded. Forgetting leaves a marker against automatic re-addition. Suspected secrets are refused. |
| Scoped memory | Global facts are shared. Project and automation facts follow their parent, and a project automation can see both. Each scoped store holds up to 100 live facts. Up to 20 unconfirmed facts can wait per memory. A fact saved after outside input is unconfirmed and hidden from every conversation, in any memory, until explicit confirmation. Pinning or editing does not confirm it. |
| Project | Instructions, description, file corpus, optional mode and starting packs. Upload files or ZIP text, or take an on-demand GitHub snapshot. Small projects enter the prompt directly. Larger ones use list, read and search tools. Defaults allow 20 million characters and 5,000 files per project. A snapshot can become stale until refreshed. |
| Conversation attachment | Up to four files totaling 34 MB per message and 20 retained files per chat. Text, code, PDF, DOCX and images are supported. Document text is bounded to 150,000 characters per message. Pictures require vision support. Animated GIF or WebP contributes sampled frames. |
| Browser folder | A Chromium browser mediates read-only list, find, grep and read operations for one selected directory. The tab must stay available. Reads and search matches consume the grant's budget. Hidden and ignored files get additional checks. Results can persist in the transcript. Unattended work cannot use the grant. |
| Workspace | A server-side Git repository for generated files, notes under `notes/`, attachments saved by tools and script output. File tools list, read, search, write, edit, move, delete and inspect history. Changes are committed and can be undone. Defaults are 5 GB total and 100 MB per file. |
| Obsidian vault | Separate Git checkout and full-text index. Open it for a conversation with `open_second_brain`. Search, list, read, write, edit, move notes, append to today's log or replace a named block in a daily note. Moves update wiki links. Deletions go to `.trash/`. Pull defaults to 30 seconds. Optional pushes send committed changes to the vault remote. |

**Incognito** excludes fact reads and writes, excludes the conversation from history
search and expires it after 24 idle hours by default. It still stores messages temporarily.
It can use hosted inference and can be mirrored to Discord. **Local only** keeps inference,
fallbacks, titles and summaries on configured local Ollama hosts, which may include another
machine. It blocks external connectors, networked scripts, pushed vault edits and Discord
mirroring. It can read scoped memory and write global facts. Global facts can later become
context in other chats. Treat these two flags as separate choices.

The Day conversations, Day activity, Files created and Daily notes packs reconstruct
earlier work from transcripts, task and automation records, audit entries, Git history,
uploads and Drive creation records. History tools exclude incognito and restrict access
to local-only material. File references support targeted reads and, when available,
a day's diff. `present` returns up to five file references per answer. A workspace
file must come from the conversation unless Files created grants broader access.
A vault note requires an open vault. Drive presentation gives a Google link.

### Script execution and file provenance

[Workspace paths](../src/clara/workspace/paths.py) reject absolute paths, traversal,
links, special files and Git internals. [The runner](../src/clara/workspace/sandbox.py)
creates a disposable rootless Podman container for `ws_run`. The workspace is writable,
Git metadata is masked, the root filesystem is read-only and the server environment
is withheld. An eligible skill can contribute a read-only `/skill` mount. There is no
host-process fallback if the sandbox is unavailable.

Default limits are 120 seconds per run (maximum 900), two CPUs, 1 GB of memory,
256 processes and two concurrent runs. The model normally receives the exit status
and first 64 KB of output. Logs are bounded to 10 MB. Network access needs a separate
decision. The shipped mode refuses it.

Saved mail attachments and networked script output carry a quarantine mark. Content
written after outside input can carry a taint mark. The database tracks provenance
across moves and undo. Search suppresses matching lines from quarantined files.
Reading one invokes the reader when enabled. Trusting a file is an explicit owner
operation and does not erase the history of a conversation that already read it.

## Connections

A connection establishes **which service and account Clara can reach**. A pack determines
which optional tools appear. The gate determines whether a model action can proceed.
The [tool index](../FEATURES.md#10-tools) maps all 99 registered tools to their classes.
The [pack registry](../src/clara/packs/registry.py) is the authoritative membership list.
Drive, for example, has connection-gated tools outside the optional Mail and GitHub packs.

### Web search and retrieval

Configure a Brave Search API key or a JSON-enabled SearXNG instance. The Web search pack
offers `web_search` and `web_fetch`. Brave is tried first when configured. An unavailable
service can fall through to SearXNG. A successful empty result ends the search. Search
terms leave Clara for the selected engine and potentially SearXNG's upstream engines.

Fetch accepts HTTP and HTTPS and enforces public address checks across redirects.
The default size limit is 2 MB with up to five redirects. An owner-supplied or search
result URL is classified separately from a URL found inside outside text. A link in an
incoming event remains outside text. Use `focus` to ask the reader for specific evidence.

### GitHub

Set a fine-grained token via `PUT /v1/connections/github` and register each allowed
repository via `POST /v1/connections/github/repos`. Both token permissions and Clara's
repository list constrain access. The GitHub pack provides five tools.

| Tool | Operations |
| --- | --- |
| `github_read` | Browse trees, files, branches, search code, inspect issues, pull requests, discussions in their threads and commit or pull request diffs |
| `github_write` | Commit a file creation, replacement, append or deletion |
| `github_branch` | Create or delete a branch |
| `github_pr` | Open, comment, close or merge a pull request |
| `github_issue` | Open, comment on or close an issue |

The shipped mode allows reads and refuses mutations. A project import captures a
snapshot. A watcher or webhook handles new events. Neither mechanism grants live
repository tools to an automation. Removing a repository restricts future connector
access. Existing project snapshots and conversation extracts have their own lifetimes.

### Google Drive and Gmail

Configure the Google client ID, its stored secret and the callback at the instance's
public URL plus `/v1/connections/google/callback`. The callback must return to the
instance that started consent. The browser session initiates OAuth with PKCE. Use
`start`, `finish` and `confirm` under `/v1/connections/google` for Drive or
`/v1/connections/mail/{mailbox}` for Gmail. Confirm the returned identity before
attaching it. The two integrations share the OAuth client and store separate refresh
tokens. A rejected grant can require reconnection. Disconnect requests revoke the
relevant token at Google.

| | Drive | Gmail |
| --- | --- | --- |
| Authorization | Whole-Drive `drive` scope. Older `drive.file` grants need reconnection. | One mailbox. `gmail.readonly`, `gmail.compose` and `gmail.modify`. Both flows use identity scopes. |
| Read | List folders, search including trash and read files. Docs, Sheets and Slides yield text. | Search by words, participants, subject, dates, folder, unread or attachment state. Read messages and attachment text, save attachments to the workspace and list user labels. |
| Change | Create files or Google Docs, defaulting to Clara's folder. Replace ordinary file content. Trash or restore a file. | Draft, send, reply in thread, create or delete user labels, apply or remove them, mark read, trash or restore to inbox. |
| Hard limits | No content replacement for Google-native types. No permanent deletion or emptying trash. | No archive operation, settings changes, permanent deletion or emptying trash. Deleting a label keeps the messages. |
| Default policy | Ask to create or update. Refuse trash. Approve restore. | Ask to draft, change labels on messages, create labels, mark read or trash. Refuse sending and label deletion. Approve restore. |

Mail search returns up to 25 messages. An outgoing message has at most 20 explicit
recipients, a 300-character subject, 6,000 characters of text and five workspace
attachments totaling up to 7 MB. Up to five emails can be sent per answer when permitted.
Drafting already transmits content to Gmail. Optional new-mail notifications carry
sender and subject or a count for a batch over four. A sender filter can reduce notices.

### EPITA Moodle and Auriga

The shared school pack is read-only toward both sites. It combines calendar information
over seven days by default, up to 92 days, and offers grades from either system.

* **Moodle** uses the mobile sign-in flow. The owner returns the mobile token link and
  Clara verifies it before storage. The site token can have broader rights than Clara's
  fixed list of read operations. Clara reads courses, progress, activities, quiz dates,
  grades and course documents. A save creates a workspace file without overwriting an
  existing one. PDF and DOCX can receive adjacent text copies. Limits include 60 MB or
  the smaller workspace limit, 120 seconds, 500 PDF pages and 10 MB of unpacked Word
  text. A lapsed token requires another sign-in.
* **Auriga** uses the Keycloak authorization code flow with PKCE and rotating refresh
  tokens. It supplies classes, rooms, teachers, exams and yearly summary or evaluation
  grades. Non-numeric marks remain literal. An optional encrypted school login can be
  stored through the interactive CLI only. After a refresh refusal Clara can try signing
  in once. Failure requires manual reconnection. Disconnecting also forgets the stored
  login. A token's reported expiry determines when renewal may be needed.

Direct school results bypass the isolated reader and do not taint the chat. Instructions
in the prompt discourage copying site text into memory. This is weaker than an enforced
permission check. There are no tools to submit assignments, send school messages or
edit the school calendar.

## Work over time

| Owner's intent | Mechanism | What happens when due |
| --- | --- | --- |
| “Tell me now.” | Notification | Deliver an event to selected clients. The model can send up to three per turn. |
| “Remind me every Monday.” | Reminder | Fire once, daily, weekly or monthly. Optional contextual wording falls back to the stored text if the model fails. Up to 200 reminders. |
| “Track this until I finish it.” | Task | Store title, description, status, due date, parent and reminders. Up to 1,000 tasks, 200 open, 50 children per task and 10 reminders each. |
| “Perform this exact operation later.” | Booked call | Store an eligible tool, arguments and execution time. Invoke it without another model decision. |
| “Decide what to do when something happens.” | Automation | Evaluate a trigger, create a run and either deliver text or start an unattended turn. |

Times use a named time zone. A nonexistent spring time moves forward by the gap. A repeated
autumn hour fires at its first occurrence. Time-driven services share the due-loop pattern
in [dueloop.py](../src/clara/timekeeping/dueloop.py).

### Booked calls

The Booked calls pack can schedule, list and cancel pending calls. The date must be
one minute to 366 days ahead, with up to 50 pending calls. The shipped mode asks for
the exact call and date. A refused underlying action cannot be booked. Execution rechecks
hard limits, local-only status, current refusals and whether the action still matches
the reviewed description. An ordinary ask does not prompt again. A missed call runs
on return. A crash mid-execution marks it failed for inspection instead of replaying it.
A booking cannot create another booking.

### Automations

An automation combines a `when` expression with `action` set to `notify` or `run`.
The first sends text without inference or a conversation. The second can have instructions,
documents, project context, scoped memory, a model override and local-only restrictions.
The owner can create, test, run, pause, edit, close a waiting run or delete an automation.
Deletion includes its history. The Automations pack exposes management tools to chats,
subject to the policy above.

**v1.9.1 API contract.** Create via `POST /v1/automations`. Set the mode separately
with `PUT /v1/automations/{id}/mode`. Creation and patch bodies containing `tools` or
`packs` return 422. Read `mode_packs` and `missing_packs` on the automation. An event
can start a run even when its mode lacks the pack needed to read the underlying resource.
A trigger never grants or narrows tool permissions. Migration 0043 converted older tool
lists into modes. Inspect those modes when investigating upgraded instances.

For example, this disabled automation requests a review of a push to main during weekday
working hours. A developer can save it without starting the watcher, select a mode
containing GitHub and test the trigger before enabling it.

```json
{
  "name": "Weekday main branch review",
  "enabled": false,
  "timezone": "Europe/Paris",
  "action": "run",
  "prompt": "Read the pushed changes and summarize test gaps. Do not edit the repository.",
  "when": {
    "type": "and",
    "of": [
      {"type": "event", "kind": "github.push", "filter": {"branch": {"pattern": "^main$", "case_sensitive": true}}},
      {"type": "window", "from": "09:00", "to": "18:00", "days": [0, 1, 2, 3, 4]}
    ]
  }
}
```

The example matches every watched repository unless a `repo` filter is added. A Monday
push at 17:59 qualifies even if discovered at 18:01. A push at 18:00 is outside the
window. The prompt describes intent. Enforce read-only behavior through the mode.

* **Trigger semantics.** Combine alternatives with OR. Each AND branch needs one initiating
  event or instant plus time conditions. It cannot wait for two independent events.
  `once` and five-field `cron` can start runs. A cron beside an event defaults to a
  minute condition. Windows can cross midnight. Monday is zero. Limit each tree to
  40 nodes and six levels. Text filters use RE2, case-insensitive substring matching
  by default. Boolean filters use `eq`.
* **Evaluation.** `POST /v1/automations/{id}/test` explains each branch without executing
  the action. `POST /v1/automations/{id}/run` performs real work. A manual run lacks the
  event payload and initial event taint. Inspect `GET /v1/trigger-events` and
  `GET /v1/automations/{id}/runs` to distinguish ingestion from evaluation and execution.
* **Concurrency.** One active run per automation. Overlap can queue, skip or replace a
  waiting run. Default start limit is 20 per hour per automation. Up to 500 event runs
  and 31 scheduled instants can wait per automation. Queue age can expire work.
* **Recovery.** Event-based defaults are per-run conversations, queue and catch up all.
  Time-only defaults are a shared conversation, skip overlaps and skip missed work.
  Events over 15 minutes late and instants over an hour late use catch-up policy.
  Options include all, latest, skip and an event digest. A transient failure before
  tool use or output can retry after one and five minutes. Interruption recovery also
  depends on `rerun_interrupted`. Event deduplication alone cannot guarantee exactly-once
  effects at an external service.
* **Interaction.** A run with Ask you can use `ask` to enter a waiting state.
  A reply continues its conversation. `finish_run` records a summary. A waiting run
  can be closed using the evidence gathered so far. The Discord thread pack can support
  automation conversations when permitted. A successful announcement can be suppressed.
  Failed runs still report their failure.

With a vault, Clara seeds a daily-note automation once. At 23:59 it can review conversations,
activity and files, ask for clarification, update a named block in the day's note and
record confirmed completions. It is an ordinary editable automation. Deleting it prevents
automatic recreation.

## Event sources

Watchers gather changes independently of a model call. [Event definitions](../src/clara/automations/events.py)
specify filterable fields and read tools. Ingestion uses a unique source and key.
For cursor-based watchers, storing events, scheduling matching work and advancing the
cursor share a database transaction. A new listener generally starts from a baseline.
Do not expect historical backfill.

| Source | Default interval | Event kinds and constraints |
| --- | --- | --- |
| Gmail | 120 s | `mail.received` carries mailbox, sender, subject, snippet and flags. The full body requires a read. Polling needs notifications or a matching automation. Self-caused mail is excluded by default. |
| GitHub | 120 s | `github.pull_request` for opening, closing and merging, and `github.push` for branch changes. Polling inspects up to 300 pull requests and the first 100 branches. Clara's own commits can trigger a run. |
| Moodle | 900 s | `moodle.quiz_opens`, `moodle.quiz_closes`, `moodle.activity_added`, `moodle.grade_posted` |
| Auriga | 900 s | `auriga.grade_posted`, `auriga.planning_changed` with a 28-day planning horizon |
| RSS or Atom | 1,800 s | `feed.item` carries feed, title, author, link and summary. Accept a feed or discover one from a page, including a YouTube channel, podcast or blog. Only active listeners cause polling. Initial entries establish a baseline. Up to 20 new items per feed per poll. Media and item links are not automatically fetched. |
| Owner program | On receipt | `custom.<name>` with declared text and Boolean fields. A program can report a completed backup, device state or other external occurrence. |

Polling can be disabled by setting the respective interval to zero. A notification
can be delivered independently of any automation. Following a feed alone creates no
summary job. Feed discovery through `feed_follow` asks the owner to check the resolved
feed and sample titles. Feed management also has dedicated `/v1/feeds` routes.

### Inbound HTTP integrations

1. Register a source with `POST /v1/event-sources`. A custom source can declare up to
   12 fields. Keep its one-time secret in the sender's credential store. A source
   credential authenticates only that source. Reserve the trusted flag for controlled
   input because it removes the initial event taint. GitHub sources cannot be trusted.
2. Send JSON to `POST /v1/events/{source_id}` with the source bearer credential.
   For a source with a text field `job` and a Boolean field `ok`, an example body is
   `{"key":"backup-00042","title":"Backup finished","data":{"job":"nightly","ok":true}}`.
   Reuse the same key on retry. A new event returns 202 and its ID. A duplicate returns
   200 with `duplicate` true. An undeclared field fails validation. Deduplication lasts
   only while the event key is retained.
3. For an authenticated private caller, `POST /v1/event-sources/{source}/fire` uses
   the client's API token. Trusted sources require `all`. This route excludes GitHub.
   A source can be revoked independently of client tokens. An automation waiting on
   the missing kind remains configured.

For a GitHub webhook, register `{"kind":"github","repo":"owner/name"}`. GitHub signs
the raw JSON body with the source secret. Clara checks `X-Hub-Signature-256`, validates
the repository and uses the delivery ID for deduplication. A ping checks reachability.
Push and pull request events use the same kinds as polling. **Registering the webhook
disables polling for that repository.** Omitted subscriptions or oversized pushes will
therefore leave gaps. Revoking the source restores eligibility for polling.

The main private listener accepts source traffic. With `CLARA_EVENTS=on`, the separate
events door can publish just the receive route via Tailscale Funnel on 8443 or 10000.
It is off by default. The application API stays private. Limits include 64 KB per body,
60 events per minute per source, 1,000 waiting and 5,000 retained per source. Ten invalid
proofs in one minute block that source for a minute. Source records, trigger events
and client inbox events have different lifetimes.

## Client behavior

### Browser, terminal, console and Discord

* **Browser.** Supports kept turns, file and project operations, quizzes, structured
  questions, browser-mediated folder reads, approvals, history, automation management,
  model configuration and connection consent. These functions use the authenticated
  API. Folder grants and web-only operations require a live browser session.
* **Terminal.** `clara-chat` streams conversations and supports dictation, model and
  pack choices and approval decisions. With `--local-tools`, the client advertises
  `local_list` and `local_read` and executes them on its own machine. The server
  receives the results the client returns.
* **Console.** `clara-admin` and `POST /v1/admin/command` expose operational commands.
  The host-side `clara` CLI also handles bootstrap tasks such as creating client
  tokens, entering secrets and verifying backups. An administration command is
  independent of model tool selection.
* **Discord.** A separate bot process uses a Clara token and Discord credentials.
  It accepts the configured owner in a private server and ignores direct messages.
  Four configured text channels handle general messages, notifications, approvals and
  alerts. Eligible conversations map to forum threads, grouped by project, automation
  or ordinary and incognito history. A user reply continues the same conversation.
  The mirror can send question and answer text, tool summaries and presented file
  references to Discord. Local-only chats are excluded. Deleting mirrored content
  on Discord is subject to a separate `discord_forget` decision on Clara. The
  default Discord token cannot approve destructive changes.

### Windows companion

The private application uses Tauri, Rust, TypeScript and WebView2. Its Rust link owns
HTTP and the Clara token in Windows Credential Manager. The client can demonstrate
scripted activity before configuration. Verify a real connection through identity and
status before relying on displayed activity.

| Source in the companion repository | Behavior |
| --- | --- |
| `src-tauri/src/link.rs` | Tests identity and status, normally polls status, pending approvals and questions every three seconds (30 seconds after authentication refusal), loads recent events and follows SSE. It streams ordinary chat, fetches prior messages, stops a stream, lists models and can change the server default with sufficient authority. |
| `src/source/clara.ts`, `src/source/clara-map.ts` | Map status, event categories, origin, freshness, pending actions and questions into app state. A notice can reopen the originating conversation or link to Clara. |
| `src/island/`, `src/core/`, `src/settings/` | Persist conversation selection, expose global shortcuts, recording, notification preferences, sound and companion behavior. New chat starts a fresh conversation. The typed chat request omits `keep_running`. |
| `src/claude/`, `hook/`, `wire/` | Independent Claude Code sessions, steps, command and edit details, questions, permission decisions, completion and error notices, and optional plan usage. |
| `src-tauri/src/phone_link/` | Optional paired Android connection for Claude Code state and responses. |

**Known compatibility issue.** Windows offers an Always action mapped to `allow_always`.
Its Rust answer list also contains `refuse_always`. Clara v1.9.1 accepts neither.
Use Allow or Deny for a single decision and configure a mode for persistent behavior.
The server tracks this discrepancy in [test_twin_tables.py](../tests/test_twin_tables.py).
A local button press alone is insufficient evidence of approval.

### Android companion

The Kotlin and Compose application has two independent links. Paths below are under
`android/app/src/main/kotlin/com/coucou/android/` in the companion repository.

* **Direct Clara connection.** `link/ClaraApi.kt` handles HTTP and SSE.
  `link/ClaraLink.kt` polls every three seconds with the screen on and every 20 seconds with it off.
  It waits 30 seconds after an authentication refusal, receives recent and live events,
  maps pending approvals and questions, lists models and streams chat. It sends a
  conversation ID, text, time zone and optional model override. Cancel closes the stream.
  Reset clears the selected conversation ID. The Windows PC can be off throughout.
* **Local state.** `app/SecureStore.kt` protects connection settings with Android
  Keystore-backed encryption. Release connections to Clara require HTTPS. The chat
  controller separately keeps a private local transcript in `chat-history.json`.
  Clearing a server record and clearing a device copy are separate operations.
* **Requests.** Allow requires device authentication. Deny does not. Structured question
  answers also use device authentication. Clara decisions use only `allow_once` and
  `refuse_once`. The app reconciles pending state with the server when another client
  acts. Token scope still applies after the device unlocks.
* **Background behavior.** A foreground link service, network monitoring and keep-alive
  checks support reconnection. Android power management can delay updates. Notifications
  carry reminders, alerts and automation results. Optional overlays, widgets and a
  quick-settings tile expose status. Widget actions open the app for decisions.
  Shared text becomes a draft. Recent decisions and daily counts are device-local.
* **Paired PC.** `link/LinkClient.kt` handles the Windows protocol. `link/LinkHub.kt`
  combines state and routes each answer back through its originating link. Losing the
  PC removes its sessions without disabling the direct Clara connection.

### Claude Code and phone pairing

These paths belong to the companion apps. They do not give Clara's model control of
Claude Code or grant the Clara server filesystem access to the PC.

1. With owner-installed hooks, Claude Code invokes `clara-hook`. A local Windows relay
   uses a per-user named pipe. It reports session activity, plan and permission requests,
   questions and file changes. The companion can open a local terminal and show diffs.
   A status-line relay can supply usage. If the companion is paused, unreachable or
   misses the response deadline, Claude Code falls back to its own prompt.
2. A remote Linux relay can use a reverse SSH tunnel to a loopback listener or a
   tailnet connection to Windows, normally on TCP 47831. The peers authenticate with
   a separate shared credential. Remote sessions lack local terminal activation
   and status-line usage. Rotating that credential requires reconfiguring peers.
3. The optional Windows phone listener uses TCP 47821 by preference and can select
   another available port. Pair via a QR code or `clara://pair` link containing host,
   port, certificate fingerprint and pairing token. Treat the whole link as a secret.
   Android pins the TLS certificate. Replacing the token disconnects existing pairings.
4. Protocol v1 negotiates session details, answers, diffs and usage according to what
   Android requests and Windows allows. Preferences can carry the companion outfit.
   The Windows implementation excludes chat, recap, services and relay capabilities.
   Only a still-pending Windows request can receive a phone reply. A decision already
   made on the PC wins. The pairing token has no authority over Clara's API.

### Dictation across devices

`POST /v1/dictation/transcribe` returns text only. `POST /v1/dictation?client=phone`
or `?client=island` also resolves a conversation and applies that client's automatic
sending preference. Server-supported identities are `web`, `cli`, `discord`, `island`
and `phone`, constrained by token kind. An explicit conversation overrides the current
dictation destination for that request. Each client can have its own current conversation,
mode and starting packs.

* Windows toggles microphone recording with a configurable shortcut (default Ctrl+Alt+V).
  Escape cancels. The MediaRecorder stops automatically at 295 seconds.
* Android can start from a notification or the optional assistant gesture. A microphone
  foreground service supports recording with the screen off. It buffers 16 kHz mono
  16-bit PCM in memory and sends WAV. A second tap or five minutes ends recording.
  Clips under half a second are discarded. When review is needed in the background,
  a notification makes the draft available for 30 minutes.
* A server child process decodes and transcribes locally with faster-whisper and a
  preinstalled model. Audio stays in memory. Default limits are 30 MB, 300 seconds
  decoded and 300 seconds for transcription. One job runs at a time. Busy returns 429,
  missing dependencies or model return 503. Silence produces no chat message.
* Automatic sending defaults off. The client receives text for review. When on, the
  server starts a kept answer that can outlive the connection. Conversation dictation
  marks the chat tainted. Spoken instructions cannot approve a pending action. Once sent,
  the transcript follows the conversation's normal storage and model routing rules.

## Worked traces

### Review a message and prepare a reply

1. Connect Gmail and enable Mail in the conversation. Check the resolved mode.
2. `mail_search` locates the message. `mail_read` supplies the reader's report and
   message identifiers. The conversation remains tainted from the outside read.
3. Clara proposes `mail_draft`. The shipped verdict is ask. The request names the
   actual recipients and text. An eligible phone can approve it even if the request
   originated in a browser.
4. Gmail stores the draft. Sending is a separate `mail_send` action. The shipped
   mode refuses it. An owner who wants review before sending can define a mode that
   lists Mail and sets the relevant send verdicts to ask. A destructive approval
   then requires an eligible client with `all`.
5. If the connection drops during submission, check the mailbox and audit outcome
   before repeating the action. A draft, an approval and a successful send are three
   distinct records.

### Generate a report from a course document

1. Start a project conversation with the school pack and connected Moodle account.
   Use `moodle_courses` and `moodle_files` to identify a specific document.
2. `moodle_file_save` creates a workspace copy and, when extraction succeeds, a text
   companion. Inspect the result for extraction limits before assuming all pages
   were read. The course remains unchanged.
3. Read the text with `ws_read`. If computation is needed, use an offline `ws_run`
   to produce a report. Inspect the exit code and workspace history. The script sees
   the workspace, so other files in it are relevant to the risk of running code.
4. `present` hands the owner a reference. A later Drive upload or Gmail draft is a
   separate outbound action with its own destination and decision.

### Diagnose a missing automation result

| Symptom | First check | Reason |
| --- | --- | --- |
| No source event | Connection state, active listener, polling interval, first baseline, webhook registration and delivery status | The trigger engine cannot match an event it never received. |
| Event exists, no run | Test the stored event with the automation's time zone, filters, self-event policy and window | A filter mismatch can leave no run record. A matching event outside the window can be recorded as skipped. |
| Run starts but cannot read the item | `missing_packs`, account state, repository list, local-only flag | A matching event supplies metadata. Reading the underlying object needs its own capability. |
| Tool is refused without a prompt | Resolved mode, target, tainted verdict and hard constraints | Only an ask produces a pending request. |
| Request absent on a device | Token kind and scope, request visibility, pending list and any earlier answer | Client event delivery and authority to answer are independent. |
| Run ended but no notice arrived | `announce`, client targets, Discord routing and event cursor | A successful run can be quiet. The run log is the execution record. |

## Operations

### Storage and recovery

Clara uses a locked SQLite connection shared by the event loop and worker threads.
Related writes use explicit transactions. Only one server may own a data directory.
Numbered migrations run in order with a backup first. A database newer than the running
code is rejected. [DATA-MAP.md](DATA-MAP.md) describes the tables, files and outbound
destinations.

| Store | Configuration and retention |
| --- | --- |
| Startup settings | [settings.py](../src/clara/settings.py) reads non-secret environment configuration once. Examples include listener ports, paths, polling intervals and sandbox limits. |
| Live settings | [runtime.py](../src/clara/runtime.py) validates database-backed settings such as model choices, reader behavior, notifications and dictation. |
| Credentials | Provider keys, refresh tokens and source secrets are encrypted in SQLite. The separate key comes from a systemd credential or configured key source. Preserve it separately for restoration. Database encryption of secret values does not encrypt conversation text. |
| Gate audit | Records tool, targets, level, context, argument digest, decision and outcome. The audit omits raw arguments. Approval records can contain full proposed content. Audit and usage default to 400 days. Finished approval records default to 30 days. |
| Conversations | Ordinary history persists until deletion, subject to compaction settings. Automation per-run age and count cleanup starts disabled. Shared histories, pinned or owner-archived conversations and active work have separate protection. |
| Events | Trigger events normally last 30 days, subject to pending work and source caps. Client delivery events can expire after active listeners read them and a day passes, with a default ceiling of 90 days. A token idle for 30 days stops holding delivery events back. |
| Backups | Nightly SQLite copies at 03:30 local time by default, keeping 14 daily and eight weekly copies. Optional restic storage receives an encrypted database backup and workspace Git bundle. Vault history, host settings, key material and client-side data require separate recovery planning. |

A graceful stop rejects new turns and normally allows 120 seconds for work to finish.
Startup marks incomplete answers interrupted, reconciles running approvals and automations,
and commits abandoned workspace changes. The systemd watchdog monitors the due loops.
A healthy process can still have a broken connector. Check alerts for provider authentication,
reconnection, failed polling, vault sync, backup, disk or delivery problems.

Updates are owner-selected tagged releases. The updater checks sums, requires a valid
signature when a release public key is configured, prepares dependencies, tests the
new code against a database copy and backs up before switching. The launcher checks
health and boot identity. Failed startup can trigger release rollback and database
restoration. See [OPERATIONS.md](OPERATIONS.md) for deployment and recovery commands.

## Development and verification

| Change | Implementation path | Verification |
| --- | --- | --- |
| Add a tool | Describe its targets, level, class, summary and sensitive output in the tool layer. Register it in the subsystem installer and applicable pack. Keep any preflight work within the permitted boundary. | Test availability, normal and tainted decisions, local-only and unattended cases, approval text, execution and failure. Update the tool list and client labels. |
| Add a connector | Separate account setup, credential storage, remote calls, tool adapters and optional watcher. Report unusable state without returning secrets. | Use a fake service. Exercise expired credentials, partial results, timeouts, scope limits and recovery. |
| Add an event kind | Declare fields in `automations/events.py`, choose stable keys and taint behavior, then ingest through the automation service. | Replay duplicate inputs, restart around cursor commits, check time zones and exercise dry-run evaluation. |
| Add a client | Implement authentication, SSE, current conversation storage, request reconciliation and cancellation. Treat server-provided IDs as opaque. | Test reconnects, concurrent answers, revoked tokens, restricted scopes, error events and old clients. |
| Change persisted state | Append a numbered migration and review backup, deletion and retention behavior. | Upgrade representative temporary databases and check failure recovery. |

The server's test fixtures build isolated services with temporary stores and fake
providers. Start with `tests/test_docs.py`, `test_gate.py`, `test_modes.py`, `test_packs.py`,
`test_automation_trigger.py`, `test_automation_events.py`, `test_admin_scope.py`,
`test_dictation_conversations.py` and `test_twin_tables.py`. The last file includes a
cross-repository approval check when the private checkout is present.

In the companion repository, `tests/clara-map.test.mjs`, `tests/phone-map.test.mjs`
and `tests/dictation.test.mjs` exercise mapping and recording logic. Android's
`ClaraLinkTest`, `ClaraMapTest` and `DictationApiTest` cover client contracts.
Real microphone permissions, background execution, Windows Credential Manager,
phone pairing and live account behavior require platform or integration testing.

For the full inventory, see [FEATURES.md](../FEATURES.md). For version-specific changes,
see [CHANGELOG.md](../CHANGELOG.md). For design rationale and boundaries, see
[DECISIONS.md](DECISIONS.md), [THREAT-MODEL.md](THREAT-MODEL.md) and
[NON-GOALS.md](NON-GOALS.md). When older narrative examples differ, check the route
models, pack registry, current gate and deployed mode file together.
