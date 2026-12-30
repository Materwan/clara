# Changelog

Every release has a section here, under its tag; the release workflow publishes that section as the release notes
(what changed, migrations, new settings). Dates are in UTC.

## v1.11.0 — 30/12/2026

**Clara asks with one tool that can carry an action, notifications have their own tab, and every answer shows on the web as it is written.**

**When you update:** a default mode file that names `ask_questions` or `ask_person` stops the server: write `ask`. Discord posts much less by default.

**A run's question reaches the phone and island apps** (their `phone` and `island` tokens), with its reminder and closing; a local-only one stays on the web. No migration.

**A surface is asked only if it may answer.** A token that may not answer an approval request (Discord for a destructive one, a script with approvals `none`) is now told nothing about it: no card, no « answer on the web site » line, no event, not listed. A Discord answer that waits on such a request says so in one neutral line. The request stays on the web site and the terminals. In Discord, a question with an action (`ask`) has its own card with **Refuse** / **Yes, run it**. No migration, no new setting.

**One question tool.** `ask` replaces `ask_questions` and `ask_person`, and can carry an action: a yes/no about one call, frozen and checked by the gate, that runs once if you accept it (« Clara wrote: », what will run, **Refuse** / **Yes, run it**). At most 3 calls per answer (was 5). A refused or expired question leaves a line in the conversation. A request answered after it expired is now refused, even before the hourly sweep settles it. Migration 0047 (two columns on approvals; mode lines, hidden tools and automation messages that named the old tools now name `ask`). **When you update:** a default mode file that names `ask_questions` or `ask_person` stops the server: write `ask`.

**A Notifications tab on the web:** every notification of the last 90 days in one place, with an unread count shared by all your devices and a mark on what was written after reading outside content. Notifications that arrived while the page was closed no longer pop up as toasts. Migration 0046 (what already exists counts as read; notifications are now kept the full 90 days). New routes under `/v1/notifications`. No new setting.

**Answers show on the web as they are written**, whoever started them: an automation, a Discord message, a voice message, the island, phone or CLI, a reminder, or the follow-up after you approve a request. The open conversation follows the answer, and its approval cards can be answered there. A lost connection is picked up again. No migration, no new setting.

**What fills the context:** a click on « N % of the context » in the web chat opens the instructions, tools, skills, summary and messages of the last reply, each with its size. Migration 0045 (conversations keep that split; it shows from the next reply). No new setting.

**Discord now shows only what you asked for.** By default `#notification` receives only Clara's `notify` calls; failed hook runs go to `#alerts`; reminders, tasks, automation results, mail, booked calls, answers, updates and run summaries in `#general` are no longer posted (switch a category back on on the Admin page; a choice you had saved is kept). `notify` can target `phone` and `island`, is cut to a short gist, and is marked when written after outside content. No migration, no new setting.

**Migrations:** 0045 (context breakdown), 0046 (notification read state), 0047 (one question tool), applied at start after the usual backup.

**Interface changes:** new routes under `/v1/notifications`; a token that may not answer an approval request no longer sees it in any route or event; `notify` accepts the targets `phone` and `island` (the `script` tokens with those names). No new setting or secret.

**Not tried:** the new Discord ask card and waiting line on a full round trip, and the `phone` and `island` targets with the apps on a real device.

## v1.10.0 — 26/12/2026

**Outside content is followed further, every write route declares who may call it, and the code is split and layered.**

**When you update:** connecting or changing GitHub, Drive, Gmail, Moodle or Auriga now needs a token with scope `all`. Global facts saved after outside content are hidden until you confirm them on the Memory page. Expect more approval cards after Clara reads outside content, earlier conversations or a synced repository.

**One import direction in the server, enforced by a test** (structure review, « Large »): tool modules moved next to their domain. No behaviour change, no migration, no new setting.

**Fixed: reading earlier conversations back now taints the conversation** when what comes back is from one that read outside content (`search_history`, `read_conversation`, `day_conversations`, `day_activity`, `files_created`, `read_created_file`). **You will see more approval cards.** Migration 0044 marks the conversations of the runs an event started. In the mode Clara made for the daily note, writing the note (`vault_daily_block`) stays approved after outside content, unless you changed that mode for this write. No new setting.

**Fixed: a call you allow after its turn ended is no longer run as untainted.** A file it wrote was left unmarked, a fact it saved was confirmed at once and a tool's « if tainted » refusal was skipped. It is now tainted when asked in a tainted turn or when the conversation has read outside content since. No migration, no new setting.

**Fixed: the files of a repository synced into a project now taint the conversation,** as `github_read` does: when `read_project_file` or `search_project` returns their text, and when a small project puts them whole in the prompt (then from the first turn of its conversations). Afterwards the `(if tainted)` verdicts apply. Uploaded files are unchanged. No migration, no new setting. Earlier conversations are marked the next time they read or are shown such a file.

**One API contract for the web site, the island and the phone:** answers recorded from the real server (`web/sandbox/fixtures/`), which a server test and a web type check hold to. No behaviour change, no migration, no new setting.

**Fixed: what a client tool returns now taints the conversation** (`clara-chat --local-tools` and the client-tools protocol). Its text is private and outside content, so afterwards the `(if tainted)` verdicts apply and a search that repeats it asks. No migration, no new setting. Earlier conversations are not marked.

**A fact Clara saved after reading outside content now stays hidden until you confirm it, in the global memory too.** It was in every prompt, tagged `[unconfirmed]`. Existing unconfirmed global facts leave the prompt and `recall_facts`: confirm the ones you want on the Memory page. No migration, no new setting.

**Fixed: Ask again, Edit and the version arrows appear on a message you have just sent,** without reloading the page. Web only.

**A tool declares its own words.** The Discord label and the web line of each tool are written with the tool and served by `GET /v1/tools`; the two hand-kept tables are gone. No text or icon changes, no migration, no new setting.

**Real types for the parts of the server (structure review, « Medium »).** The 17 `Any` fields of `Services` have their classes, and CI runs mypy on `auth`, `gate`, `secrets` and `workspace`, with no error. No behaviour change, no migration, no new setting.

**Save, then tell (structure review).** A notification is now written in the same transaction as what it reports (reminders, tasks, new mail, automation runs, booked calls, approval requests, the Discord stop alert), so a failure between the two no longer loses it. The web site, `clara-chat` and the Discord bot move their event cursor only after showing an event (`GET /v1/events/stream?ack=client`), so an outage of Discord or a dropped connection brings it again, at the price of a possible repeat. One conversation that Discord refuses no longer stops the mirror, and a mirrored message deleted by hand is posted again. The island and the phone are unchanged. No migration, no new setting.

**Slow work no longer stops the server (structure review, « Medium », audit theme 4).** Reading attachments, web pages, mail, PDF and Word files, and walking the second brain or the workspace, now run on four threads of their own, so streams, approvals and reminders go on meanwhile. Two patterns that could take minutes on hostile text (a note full of unclosed `[[`, a Moodle name of `<` and spaces) are now linear, and refreshing the vault's search index no longer holds the database during the walk. No migration, no new setting.

**Shared helpers (structure review, « Medium »).** No migration, no new setting. A web page or a mail whose `<head>` is never closed (or a mail with an `<embed>`) is no longer read as empty. Drive and GitHub requests are tried again after a 429 or a 503 (never a POST after a 503), as Gmail's were. A repository named with `.` or `..` segments is refused. A control character can no longer hide a `..` in the path of an imported file. A task's reminder plan is no longer lost when the model writes braces after its JSON. Approval cards turn more blank-looking invisible characters into spaces.

**Every write route declares the approval scope it needs, and changing a connection now takes scope `all`.** GitHub (token, repositories), Google Drive, Gmail, Moodle and Auriga could be connected, changed and disconnected by any live token (the Discord bot's, a script's); those routes, and `/school disconnect` in the console, now refuse a token without scope `all`. The web site, the terminal and the console have it. A write route that declares nothing is open to scope `all` only, and a test fails on it. No migration, no new setting.

**Migration:** `0044_taint_event_runs` marks the conversations of past event runs as having read outside content.

**Interface:** new `GET /v1/tools`; the event stream accepts `ack=client`, confirmed with `POST /v1/events/ack` (older clients behave as before); connection writes need scope `all`. No new setting or secret.

**Not tried:** Discord, a real Google, Moodle or Auriga account, a real phone. The island and phone changes for this release live in their own repository and are not merged there yet.

## v1.9.1 — 02/12/2026

**An automation receives a mode, not a list of tools.** One migration (0043, which makes a mode for each automation that had a list of tools or packs, then drops the two columns). Read « Automations receive a mode, not a list of tools » before updating: it changes the API (`tools` and `packs` of an automation are refused with a 422), how a run gets its packs (its mode's only, so web search is on in a run only when its mode lists `web`), and the Automation page. **Not tried** on your real automations, with a real model, on Google, on Discord or on the island and the phone.

**Automations receive a mode, not a list of tools (migration 0043; changes the API).** An automation no longer has its own `tools` and `packs`: its mode (its own, else its project's, else the default mode) lists the packs its runs get and decides every call, and a trigger no longer narrows the tools (`tools_for`, `effective_tools` and the run's `only_tools` are gone). A run's conversation starts with its mode's packs only (web search is on in a run only when its mode lists `web`); a run started by a mail has the Mail pack only when its mode lists it. Clara's `automation_create` and `automation_update` lost their `packs` and `tools` arguments; she still chooses no mode, so what she makes follows its project's mode, else the default. **Migration 0043 keeps what each existing automation could do:** for each automation that runs Clara it makes a mode from its list (its packs, and a `refuse` line, normal and tainted, for every tool it could not use and would now see; an automation with no list got the read tools of its trigger's kinds and `notify`, so its mode refuses the rest), copies the mode it already had (its own, else its project's) first, shares one mode between automations with the same result (named for the first automation, or `Notify only`, `Mail hook`…) and one audit line says each mode made, then drops the two columns; a notification automation gets no mode, and the daily note is made with a mode `Daily note`. The new modes show in the Modes page; the migration's limits (an automation with an event and an instant in its trigger gets the event's read tools for both, and a line of an old mode with no tool still outweighs a refusal) are in its docstring. **An API client must change:** `POST` and `PATCH /v1/automations` now answer 422 to a body that has `tools` or `packs` (the body is strict), and `PUT /v1/automations/{id}/mode` is how a mode is chosen; an automation's JSON loses `packs`, `tools` and `effective_tools` and gains `mode_packs` (the packs of its resolved mode) and `missing_packs` (the packs holding the read tools of the events it waits for that its mode does not list), and the test probe (`POST /v1/automations/{id}/test`) shows `mode` and `packs` instead of `tools`. **The Automation page:** its « Special tools » and « Tools of the run » fields are gone; a run's form has a **Mode** field (the modes you made, or following the project or the default), an « Edit the modes » link, a line with the packs of the mode and a hint when the events the trigger waits for are read with a pack the mode does not list (it informs, it never blocks a save); the mode is set after the automation is saved, and the Test dialog shows the mode and its packs. **Not tried:** the migration on a copy of real data, a real model on a run in a migrated mode, the Automation page.

## v1.9.0 — 02/12/2026

**Clara loads her tool packs herself, works on while a card waits and while sub agents work, and the 2026-11-27 audit's critical fixes land.** One migration (0042, a `hidden` column on messages). Read « Clara loads the tool packs herself » and « Clara goes on while a card waits » before updating: they change how a mode's packs and a waiting card behave. **Not tried** with a real model, on Google, on Discord or on the island and the phone.

**A stopped sub agent is no longer woken by an answer; sub agents load packs themselves.** Stopping a sub agent (its page's Stop, Clara's `stop`, or its parent's stop) now withdraws the requests it still had waiting: they are refused by the server, told, and not run. Before, answering one of them later started a hidden follow-up turn that resumed the stopped sub agent, which asked again, one batch after another, while its card said Failed. An answer to a request of a sub agent that is `failed` now starts no follow-up (it stays untold until its parent sends it a new task). A sub agent also gets `load_pack` and `unload_pack` as a chat does: it starts with its parent's packs, its mode's packs are only what it may load, and a sub agent of a run nobody watches has neither tool. An automation's conversation is unchanged. No migration.

**No plan yet is a normal answer; the side panel closes when the window narrows; the panel stores moved (structure review, « Small », done).** `GET /v1/conversations/{id}/plan` now answers `200` with `null` when the conversation has no plan yet, instead of a `404` the browser's console logged as an error at every conversation opened with the Plan pack on; a conversation that does not exist is still a `404`. No other client calls it. In the web site, a side panel open beside the chat no longer stays open as a drawer over the page when the window is narrowed to a phone's width: it closes (the choice made with the panel button is kept). The stores of the side panel (`forms.py`, `quizzes.py`, `asks.py`: the `qcm` quizzes and the `ask_questions` answers) moved from `connectors/` to a new package `clara/panel/`, and the unused `WEB_TOOLS` left `agent/turn.py`. No behaviour change there, no migration, no new setting.

**Sub agents work in the background, and their report resumes Clara (end of the « Background work » item).** `delegate` now returns at once (« Sub agent X started: it works in the background ») instead of waiting for the report, so Clara can start several sub agents and go on with her answer; at most `sub_agents_max` (5) work at the same time per conversation, and one more is refused as before. When a sub agent ends, its report resumes her in the same answer, the same way as an answered card: what ends while she is writing comes in one resume before her next model call, and one that ends when her answer has ended resumes her at once. The answer waits as long as a sub agent works (no ceiling); stopping the answer stops its sub agents, as before. A report that ends after her answer ended (it had used its last tool round) resumes her in a short follow-up turn. The report is a hidden message, as an approval's outcome is: she reads it now and in her next turns, no client shows it, and it still keeps the conversation tainted. The web line says what she waits for (« Clara waits for: sub agent « Library hours » (2 of 3) »: `waiting` items of kind `sub_agent` with `title`, `position` and `total`), and the side panel reads its cards again when that line changes; Discord shows no line. An automation's or a reminder's run waits for its sub agents and resumes the same way. Approving a `stop` card asked during a wait now wakes the wait at once (the card is background work like any other; it was waited for in place). A server stop marks the sub agents that were working `failed` at the next start, as before. No migration, no new setting. **Not tried** in a browser or with a real model.

**Only a `web` token signs in to the web site; small structure fixes (structure review, « Small »).** `POST /v1/auth/web-login` now answers 403 to a valid token of another kind (`cli`, `console`, `discord`, `script`): « Only a web token signs in to the web site; this one is a cli token. » It is not counted as a failed sign-in. Make a `web` token (`clara token create <name> web`, or the Admin page) if you signed in with another kind; a browser already signed in with another kind is signed out at its next request. The Discord mirror's tool line and the web site's tool notes now name every tool (44 and 16 were shown by their raw name, audit DUP-13), and four tests keep twin tables in step: the mirror's `LABELS` and the web's `NOTES` against the toolbox, the client names against `auth/tokens.py::CLIENTS` (API-28), and the island's approval answers against the server's (skipped without the `coucou` checkout; expected to fail until the island drops « Always », ITS-2). Unused code listed by the audit was removed (API-30, AUT-17, PAK-33, SEC-22, AGT-21, where nothing used it; `"/health"` left `OPEN_PATHS`, where it was never reached). The heavy-feed timing test measures CPU time with a 10 s limit instead of wall time with 3 s, so a loaded machine no longer fails it.

**Clara goes on while a card waits, and resumes when you answer it (migration 0042, `CLARA_APPROVAL_WAIT` now one hour).** A call that asks for your permission now returns at once (« Waiting for permission (request #N) ») and Clara goes on with the rest of her answer instead of stopping at the first card. When her answer ends with a card still open, the chat waits for your answer, up to `CLARA_APPROVAL_WAIT`, whose default goes from 600 s to 3600 s, and resumes her as soon as you answer: the action runs and she goes on in the same answer. Answers given while she is still working are given to her together, at the end of the model call. A line above the box says what she waits for (« Clara waits for: approval #12 », the new `waiting` event); Discord shows no line. What she is told when a card is answered is a hidden message (new column `messages.hidden`, migration 0042): she reads it in this answer and the next ones, and no client shows it, so a late answer's follow-up no longer shows « [Approval update] … » as a message of yours. A hidden result still keeps the conversation tainted when its tool read outside content. Sub agents (`delegate`) still wait for their report: that is the next step of the same TODO item (now done, above).

**Clara loads the tool packs herself (changes how a mode's packs work in a chat).** In a chat, the packs a conversation's mode lists are now the packs Clara may load herself with `load_pack` (and remove with `unload_pack`); they are no longer switched on at each turn, so a pack you or she switches off stays off. A loaded pack is saved with the conversation and shows in the « + » menu, which still switches any pack on or off. Loading asks nothing, even after outside content (new class `pack_load`, approve when tainted too): a pack grants no permission, each call of its tools follows the mode. A pack the mode does not list is refused at the call. An automation's run keeps getting its mode's packs at each turn and has neither tool; a sub agent starts with its parent's packs and loads others itself as a chat does (not in a run nobody watches). The shipped default mode file keeps `packs = []`: tick there (or in a mode) the packs she may load. A default mode file without a `pack_load` line takes the built-in one. No migration. Tried in a browser with a scripted model, **not** with a real one.

**Permission tags follow the answer.** A tool call held for your permission no longer keeps its « asked permission » tag after the answer: it shows how the request ended (no tag and the tool's real result when it was done, `failed`, `refused`, or `not run` when nobody answered in time), in the main chat and in a sub agent's conversation, and changes without a reload. The stored result Clara reads is not rewritten. Interface change: `settled` on `GET /v1/conversations/{id}` (how the requests named by its stored results ended), and a refused request's `result` is now its refusal text instead of an empty one. No migration. **Not tried** in a browser.

**A script can no longer make the host's git run a command (audit SEC-1, critical).** A git repository a script left in the workspace (its `.git` with a filter driver in its config) made the server's `git status` and `git add` run that command as the `clara` user, outside the sandbox. Before each workspace commit every nested `.git` is now removed, so a cloned repository is committed as plain files and loses its history; gitlinks are kept out of the index, git runs with submodules ignored, and a run's commit takes the workspace lock. No migration, no new setting.

**Only a token with scope `all` changes the administration (audit API-1).** The writes of the Admin and Models pages' routes (tokens, secrets, runtime settings, debug, stop, restart, back up now, update, providers, models) answer 403 to a token without approval scope `all`, and the console's commands that change the same things (`/tokens` and `/secrets` but `list`, `/stop`, `/restart`, `/update <tag>`, `/provider enable|disable`, `/model`, `/models show|hide`, `/fallbacks`, `/upkeep`, `/debug on|off`, `/backup now`; their reading forms stay open) answer `Error: …`: before, any token, the Discord bot's included, could make itself `all`. The island and the phone (`script` tokens with `--approvals all`) and the web site are unchanged. No migration.

**A search pattern can no longer freeze the server.** `ws_search` and `search_project` with `regex=true` now run the pattern on RE2 (`google-re2`, as automation filters do), in time linear in the line: a pattern such as `(a+)+$` used to stop every conversation, the due loops and the API for hours on a line of 40 characters. RE2 has no lookahead, lookbehind or back-reference: such a pattern comes back to Clara as an error that says so. A search without `regex` is unchanged. `ws_search` also reads the files in a worker thread instead of on the event loop. No interface change, no migration.

**Outside text around the reader, local-only text kept in (audit CON-3, SEC-4, SEC-6, SEC-7, SEC-9, PAK-10).** An address from outside (a search result, a page and its links) is shown up to 80 characters, then cut with a `link:` ref that `web_fetch` takes in its place; a mail address whose local part is over 32 characters or has more than four separators shows as « (unreadable address) ». What a script with the network prints is read by the quarantined reader (failing closed), as its files are; a `.gitignore` no longer keeps a file out of the workspace's commits (so out of the marks), and a script's copy or move of a marked file is marked. In a local-only conversation `notify`, `remind` and `add_task` never target Discord (a list naming it is refused), and `search_history` and `day_activity` no longer show a local-only conversation's or automation's text to another conversation; `update_task` from a local-only conversation is refused on a task shown on Discord or on every client. The files of a folder marked before SEC-1 (a repository a script cloned) get the folder's mark when a commit brings them in, and you trust them file by file as usual. No migration.

**Fixes from the 2026-11-27 audit (CON-1, PAK-2, PAK-1).** A mail whose header holds a malformed encoded word (`=?utf-8?b?a?=`) no longer stops the mail poll for good nor breaks `mail_search` and `mail_read`: the header is shown as written, and a message that still cannot be read is left out of a listing with a log line (its id only). `vault_edit` now runs the secret check on `new_text` and `append`, as `vault_write` and `vault_daily` do: a key or token written through it asks first in every mode. `read_created_file` in `mode=diff` reads one file only: git gets every path literally (`--literal-pathspecs`, in the workspace and the vault), a workspace reference must be one file (a folder, now or on that day, a link, `*` or a pathspec such as `:(glob)` is refused; a file deleted since still shows its diff), so a marked file can no longer be read through a pattern around `ws_read`; a vault reference in a hidden folder (`.obsidian/`, `_templates/`, `.trash/`) is refused. No interface change, no migration.

**The token's kind says which client calls (audit API-2).** The server no longer believes the `X-Clara-Client` header: any token could claim `web` or `discord` with it, so a script that may answer nothing was shown Clara's questions and could answer them, could ride « Approve all next », and could read the Discord bot's mirror and events. The header is now ignored. `POST /v1/dictation?client=` is checked against the token's kind (403 `wrong_client` otherwise): `web` only for a `web` token, `discord` only for the bot's, `island` and `phone` for a `script` token, `cli`, `island` and `phone` for a `cli` token. With one token of its own kind per client nothing changes; a browser signed in with a non-`web` token loses the question card and the web-only actions, a bot whose token is not of kind `discord` gets 403 on `/v1/discord/*`, and `clara chat` with a `console` token records its conversations as `console`. No migration.

**An approval request shows the whole call (audit, fix first 3).** A script's request (`run`, `run_network`) shows its whole command instead of its first line cut at 120 characters, and the requests that send a text out show it whole: a Drive file, a GitHub change (title, commit message, file or comment), a vault note or edit, a draft, a page address, a web search. Its first line names the call and previews the text (`Run with network: curl -s … (12 lines)`), so a client that shows one line still sees what it is. A control or format character in that text (a right-to-left override, a zero-width space) is shown as its code, `<U+202E>`. A request is never stored cut: a call whose request would be longer than its class's cap (8,000 characters for a command or a draft, 24,000 for a file, a GitHub change or a note, 2,000 for an address or a query) is not made when it would ask, and Clara is told to make it shorter; a call the mode approves runs as before. The web card shows « Why it asks » above the text, which now scrolls inside the card. On Discord a request too long for one message no longer fails silently (nor stops a Discord-started answer): it is posted with its reason, the start of its text and a pointer to the web site, and its **Allow once** is disabled; the server also refuses (403) an allow from a Discord token for such a request. Discord's 2,000 is counted in UTF-16 units. Interface change: the `summary` of these classes is multi-line (the preview line, a blank line, the whole text). No migration, no new setting. **Not tried** in a browser or on a real Discord.

**Fixes from the 2026-11-27 audit: the taint leaks, part 1 (AUT-2, AUT-3, AGT-2 / SEC-8, AGT-3, CON-4).** The turn that closes an automation run nobody answered now keeps the run's limits (tainted, and only its tools), as the turn after one of its approvals did. A run an event started now taints its conversation for good, and the conversation's title is the automation's name with the event's kind and number (`Invoices — mail.received #12`) instead of a mail's sender and subject or another title a stranger wrote: this also renames the Discord thread of new runs; the thread's first line still shows the event's title. After outside content Clara can no longer replace a fact or forget a confirmed one in the global memory (as already in a project's or an automation's), and at most 20 unconfirmed facts wait in the global memory. With `CLARA_PURGE_SUMMARISED=true`, a conversation that read outside content stays tainted after its summarised messages are deleted. A tool that reads outside content now taints the turn even when its call fails, and the web and Drive errors no longer quote a redirect's address, a server's error text or a long host. No migration, no new setting.

## v1.8.1 — 27/11/2026

**Sub agents follow their mode after outside content, Clara answers during a wait, and the side panel folds.**

**Sub agents follow their mode after outside content (reverses a rule of v1.8.0).** A sub agent that read untrusted content is no longer asked for the classes the tainted-turn rule raises whatever its mode says: its mode decides, as in any conversation, so a mode that approves mail sending in a tainted turn now lets a sub agent that read a page send the mail with no card (the built-in default mode still asks). The secret check still asks in every mode. A sub agent's request is the ordinary card plus the line `From sub agent "<title>" of this conversation`. No migration. Tried in a browser with a scripted model, **not** with a real one.

**OpenCode Go models show their real context window.** The window of each `opencode-go` model now comes from models.dev (the table written by `scripts/refresh_opencode_models.py`, now 44 models), not 131,072 for all; a model the table lacks keeps 131,072 and is shown as « (assumed) » on the Models page and in the context ring's tooltip, and the new runtime setting `opencode_go_windows` (`model=tokens,…`) overrides one model's window. A bigger window lets the per-message limit rise to half of it and drops fallbacks with a smaller window than the chosen model; the other limits keep their own caps. Interface change: `assumed` on each model of `GET /v1/admin/models` and on `context` (`GET /v1/conversations/{id}`, the `done` event). No migration.

**The side panel's sections fold.** In a conversation's side panel, **Sub agents** and **Made here** (its title now shows whenever it has cards, not only beside sub agents) fold and unfold by their title; a folded title shows how many cards it holds (« Sub agents · 2 »), and « 1 asks you » when a sub agent has a request waiting for your permission; a new card opens a folded section again; the plan card does not fold. The choice is kept in the browser, one key for each section. Display only: no interface change, no migration.

**Clara answers you while she waits.** A message you write while Clara's answer waits for a sub agent's report, for an approval card or for the answers to `ask_questions` now reaches her: she reads it at the wait point (never in the middle of a model call), answers it with the context of the conversation as a reply of its own, and the same wait goes on (the sub agent keeps working, an open card or question stays open and is asked again after her answer, and a message is never an answer to it). Only the web site may write during a wait, through the new route `POST /v1/conversations/{conversation_id}/run/messages` (text only; a token that is not the web site's gets 409 from it, and so does the web site outside a wait; `POST /v1/chat/stream` is unchanged, its 409 for a busy conversation comes only with `keep_running`); `/goal` runs are not concerned. The stream has two new events, `wait` and `interjection`. **New tool `stop(sub_agent)`** (97 tools): offered only to her answer to such a message, it stops a sub agent you asked her to stop; its new class `subagent_stop` asks each time (default mode: ask, also when tainted; « Approve all next » never covers it), and approving it ends the sub agent's task marked interrupted, as the Stop button of its page does, and the parent is told it was stopped. **Interface change:** while she waits the web box stays open (also during `ask_questions`, whose questions now sit above it), with Send beside Stop. A default-mode file made before this release takes the built-in line for the new class. No migration. Tried in a browser with a scripted model, **not** with a real one.

**Smaller changes.** The composer's **Send** and **Stop** buttons keep their 40 px width on a phone: a flex row squeezed them to 20 px at 390 px wide. The notes about the 409 of `POST /v1/chat/stream` are corrected in `FEATURES.md` and `docs/DECISIONS.md`; the route itself is unchanged. No migration. Settings: the new runtime setting `opencode_go_windows` (above) is the only one.

## v1.8.0 — 26/11/2026

**Sub agents on the web site, command display in the chat box, and the fixes found testing them.**

**The web chat box draws commands.** A text that starts with a command (a skill of the conversation's project, or `/goal`) shows the name in the accent colour
and the monospace font; once the name is followed by one space, the arguments it expects appear after it in faded text until you type a letter (the line
« Arguments: … » under the box is gone). The `/` menu lists every command, `/goal` included (it was hidden while typed), and now finds names by their
letters in order (`addir` finds `add-dir`). A sent message that starts with a command is drawn the same way in its bubble. What is sent is exactly what is
typed. **`goal` is now a reserved name:** a skill can no longer be added with it (it was shadowed by `/goal` anyway). **Interface change:** new route `GET /v1/commands?project=<id>|none`,
the one list of commands (`name`, `kind`, `argument_hint`, `description`, and for a skill `scope` and `projects`). No migration. **Tried in headless Chromium** (1280 and 390 px, light and dark, a scripted model);
**not tried** on a real phone, with an IME, or in Safari and Firefox.
**Sub agents: Clara hands a task to a conversation of its own.** New tool `delegate(task, title, sub_agent?)`: it starts a sub agent that works in its own conversation with the tools, mode and model of its parent, and waits for its report (cut at 20,000 characters, said when cut); `sub_agent` sends a new task to one of the conversation's sub agents, queued behind its running task. The report is outside text (the parent is tainted, as after a web page), a sub agent that read outside content asks for the classes the tainted-turn rule raises in every mode, even one that approves everything, an approval inside a sub agent does not hold its parent, and a sub agent may end with a question. 3 levels deep (fixed in the code), 5 at the same time per conversation (new runtime setting `sub_agents_max`). Sub agents are not listed in the history or mirrored on Discord. Migration 0041 (`conversations.parent_id`, table `sub_agents`). `delegate` cannot be booked. **On the web site:** a **Sub agents** section in the conversation's side panel (a card for each: title, state, what it did or waits for, and a link to its conversation, which is an ordinary chat page with its own box, tools, mode and model), and the setting **Sub agents at the same time** on the Admin page. Interface change: new route `GET /v1/conversations/{id}/sub-agents`, and a `parent` field on every conversation.

**Migrations.** 0041 `sub_agents` (adds `conversations.parent_id` and the table `sub_agents`). A backup is taken before it runs, as always.
**Sub agents, polish:** a sub agent now copies its parent's model setting (the default when the parent follows it) so its Model select is no longer blank, the Admin field «Sub agents at the same time» checks the number itself (Save is disabled and a message shows for 0, 21 or an empty field), and the header words «Parent conversation» and «Outside content» read with their space again.
**Sub agents, live view:** the conversation of a sub agent, opened while it works, now shows its answer as it is given (and catches up when opened late) instead of the task message alone, because its task is now a run like any chat answer; the stop button of that page now stops the sub agent, and its parent is told it was stopped. No interface change, no migration.

## v1.7.0 — 26/11/2026

**Voice dictation, `/goal`, and a Plan pack.** You can dictate to Clara from the web site, the terminal, Discord, the Windows island and the phone app
(transcribed on the machine that hosts her, the audio never kept, the conversation outside content for good); `/goal <condition>` keeps her working on
a conversation until a judge finds the condition met; and a new **Plan** pack lets her keep a plan for her work, shown read only in the web side panel.
**Tried for real before this release:** the dictation with the real transcriber (`small`) from the Windows island and the phone app on a throwaway server
(2026-11-24 and 25), and the plan card in headless Chromium. **Not tried:** the web microphone with a real voice and the real permission prompt, `/goal` and
the Plan pack with a real model, the terminal `/dictate` with a real recorder, Discord voice messages on a real Discord.

**What changes when you update.**

- **Dictation needs a model, once.** Releases now carry the `dictation` extra (faster-whisper, PyAV, CTranslate2: the release is bigger). Run
  `/dictation fetch-model` once (about 500 MB from Hugging Face, the only time it uses the network). Without it a dictation answers that the model is
  missing; nothing else is affected.
- **Known limits of dictation, found in the real tests.** (1) A dictation near the 5-minute limit can fail: the transcriber runs under a memory cap
  (`dictation_memory_mb`, 4,096 MB) and a timeout (`dictation_timeout`, 300 s) that were measured on short clips, and a 5-minute clip failed with « The
  transcriber stopped without an answer » on a loaded 4-core machine. Keep dictations short, or raise those two runtime settings. (2) Under heavy load a
  transcription can fail the same way; try again. (3) The silence filter catches silence but ambient noise or a long quiet room can still produce words.
- **The web site may use the microphone.** The `Permissions-Policy` header was `microphone=()` and is now `microphone=(self)` (camera and location stay
  off). The microphone opens on a button press only and every track is stopped when the recording ends (`docs/THREAT-MODEL.md`).
- **Nothing to change in `/etc/clara/default-mode.toml`:** there is no new action class. A dictation never answers an approval, and automatic sending
  (off by default, per client) is changed only by a token that may answer every request.
- **The Plan pack is off** in a new conversation, until you tick it for a conversation or an automation.
- **Automatic sending, mode and packs of the island and the phone app** can be set from the apps themselves (a separate repository), with their own token.

**Interface changes.**

- New routes: `POST /v1/dictation/transcribe`, `POST /v1/dictation`, `GET /v1/dictation/clients[/{client}]`, `PUT /v1/dictation/clients/{client}`, `POST
  /v1/dictation/clients/{client}/conversation`, `GET` and `POST /v1/conversations/{id}/goal`, `GET /v1/conversations/{id}/plan`.
- New stream events `goal_turn`, `goal_state` and `plan`; the conversation list says `dictation: true`.
- New tools `plan_set` and `plan_update` (95 tools). New runtime settings `goal_turns`, `goal_minutes`, `dictation_model`, `dictation_language`,
  `dictation_max_seconds`, `dictation_max_bytes`, `dictation_timeout` and `dictation_memory_mb`.
- New terminal command `/dictate`; a Discord voice message in a conversation's thread is dictated into it. `/goal` is on the web page only for now.

**Migrations.** 0038 `goals`, 0039 `dictation_clients`, 0040 `plans`. Each adds one table. A backup is taken before they run, as always.

**A Plan pack: Clara keeps a plan for the work she does.** New pack **Plan** (off in a new conversation; chats and automations) with the tools `plan_set` (create or replace the
conversation's plan: a title and a flat list of steps, an empty list removes it) and `plan_update` (the status or the note of steps by number). A step is `todo`,
`doing`, `done` or `dropped` (several may be `doing`), with at most 30 steps, 200 characters a step, 300 a note and 100 the title. The plan is stored on the server and
shown to Clara at the end of her prompt at every turn the pack is on; a step written after outside content is marked (`outside`) and asks nothing, since every risky
action still goes through the gate. New route `GET /v1/conversations/{id}/plan` (read only) and stream event `plan`. Migration 0040 (table `plans`). The plan tools
cannot be booked. **The web chat shows the plan** as a read-only card at the top of the side panel: title, progress (« 3 of 4 done »), numbered steps with a status mark
(to do, in progress, done, dropped) and the note of each, a visible tag on a step written after outside content. The panel opens by itself on the first plan unless you closed it, the plan
is read again when a conversation is opened (an automation's too) and follows Clara's changes live, and a finished plan stays until she replaces or removes it. The tool lines read
« Set the plan » and « Updated the plan ».

**`/goal`: Clara keeps working on a conversation until a condition is met.** `/goal <condition>` sets a goal on a web
conversation: Clara keeps taking turns, with no new message, until a judge (one model call, no tools) finds it met or impossible, or a limit is
reached (10 turns and 15 minutes of model time by default, the runtime settings `goal_turns` and `goal_minutes`, or `--turns`, `--minutes` and
`--model` for one goal). A limit, an approval, a Stop, a failure and a restart pause the goal; `/goal --turns 5` adds turns and resumes it. A turn
limit is not a spending cap: each turn costs two model calls. New routes `GET` and `POST /v1/conversations/{id}/goal`, new stream events `goal_turn`
and `goal_state`. **On the web page**, a message that starts with `/goal` goes to the goal and not to the model (with a hint of its syntax under the box), one line above the box shows the goal (turn, minutes, pause reason, **Stop**, **Resume**, **+5 turns**, **+10 min**, **Clear**), and a goal's messages are thin dividers in the conversation; the terminal and Discord come later. **Migration `0038_goals.sql`** (a `goals` table), **new runtime settings**
`goal_turns` and `goal_minutes`; the usage log has a `judge` kind.

**Dictation no longer types « Merci. » for silence.** The transcriber now drops a segment Whisper itself rates above 0.6 `no_speech_prob`, on that alone (the library also wanted a low `avg_logprob`, which noise hallucinations never had); a dictation with nothing left says *Nothing heard*. Measured on the real model with synthetic noise and speech, not on the recording that showed the problem. No setting, no migration.

**Voice dictation, the transcription part.** `POST /v1/dictation/transcribe` takes a recording (webm or ogg with opus, m4a, wav, any
`audio/*`) and returns `{"text", "seconds"}`, transcribed on the machine that hosts Clara with faster-whisper (`small`, int8, French by
default), in a child process killed on a timeout. At most 5 minutes of decoded audio and 30 MB, one dictation at a time (a second gets a
429), and the audio is never kept. This route sends nothing into a conversation (the next paragraph does). **To use it:** releases now carry the new `dictation` extra (faster-whisper, PyAV,
CTranslate2: the release is bigger), and you run `/dictation fetch-model` once (about 500 MB from Hugging
Face: the only time it uses the network). New runtime settings `dictation_model`, `dictation_language`, `dictation_max_seconds`,
`dictation_max_bytes`, `dictation_timeout` and `dictation_memory_mb`; `scripts/dictation-bench.py` measures it on your machine. No
migration. **Not tried with real speech on the real machine when this was built.**

**Voice dictation, into conversations.** New `POST /v1/dictation?client=<web|island|phone|cli|discord>`: the same audio, and the text goes
into the client's current dictation conversation (or the one you name with `conversation=`, or a new one titled `Dictation · phone · 23
Nov 14:05`). The conversation is tainted from then on, an existing one included: every outside write there still asks, facts are kept
`[unconfirmed]`. Each client has `auto_send` (off): off returns the text for you to send, on sends it at once in a run that goes on with
the phone locked. A dictation never answers an approval. `GET` and `PUT /v1/dictation/clients[/{client}]` hold the settings, with the approval
mode and tool packs of a new dictation conversation (changing them takes a token that may answer every request), and `POST
/v1/dictation/clients/{client}/conversation` starts a new one. The conversation list says `dictation: true`. Migration 0039; deleting a mode
a client uses moves it to the default mode (the 409 counts them as `dictation_clients`). The web part is the next paragraph. **Not tried with real speech or on
a phone when this was built.**

**Voice dictation, the terminal and Discord.** In `clara-chat`, `/dictate` records from the microphone with `arecord` (package `alsa-utils`)
or `parecord` (`pulseaudio-utils`), whichever is installed (a new Python library is not needed), stops at Enter (or after the server's
`dictation_max_seconds`), and puts the transcript on the prompt line to edit and send; if the `cli` client's automatic sending is on, the
terminal follows the answer instead. It says once that a dictated conversation stays tainted. In Discord, a **voice message** from you in a
conversation's thread is dictated into that conversation (client `discord`): with automatic sending on, the thread shows your words as a
question and the answer follows; off (the default), the bot replies `Transcript, nothing sent: …` for you to copy, edit and post. A voice
message too big or too long is refused before it is downloaded; one that would start a new post is not dictated. Neither client answers an
approval from a transcript. No migration. **Not tried with a real microphone, a real recorder or a real Discord voice message when this was
built.**

**Voice dictation, on the web site.** A microphone button in the box you write in: press it to record (a timer shows), press again to stop and send; Cancel or
Escape drops the recording, and it also stops by itself at the longest dictation (`dictation_max_seconds`, 5 minutes), and, without sending anything, when the page is hidden or another conversation is
opened. The audio goes to `POST /v1/dictation?client=web` (into the open conversation, or on a new chat into the web client's own dictation
conversation, which the page then opens). With automatic sending off the text lands in the box for you to read and send; on, it is sent at once and
the page follows the run as for a goal. A new **Settings > Dictation** page holds, per client, automatic sending, the mode, the tool packs, the current dictation conversation
and **New dictation conversation**; the list of conversations shows a microphone on dictation ones, and the Modes page counts and confirms the
dictation clients that use a mode before it is deleted. **A guarantee changes:** the site's `Permissions-Policy` was `microphone=()` and is now
`microphone=(self)` (the camera and the location stay off). The microphone opens on a button press only and every track is stopped when the
recording ends; the strict content security policy is the other limit (`docs/THREAT-MODEL.md`, `docs/DECISIONS.md`). A dictation conversation is outside
content for good, and the page says so (Settings, the button's help, the conversation's header). The microphone needs a secure page: Clara's Tailscale
https address, or localhost; elsewhere the button explains. No migration, no new route. **Tried in headless Chromium with a fake microphone and a scripted
transcriber only: not with a real microphone, a real model, or the real permission prompt on the https address.**

## v1.6.1 — 22/11/2026

**Drive reaches your whole Drive, restore for Drive and mail, a kept question, and a Modes page that follows the packs.** A question is now
stored the moment it is sent, so a stop, an error or a server stop no longer loses it; Clara can restore a file or a mail from the trash;
Drive uses Google's `drive` scope (the Picker is gone); and a mode's table lists only the tools whose pack it switches on.
**Not tried on real systems when this version came out:** everything about Google (the real `scope` in a refresh response, Google refusing
to trash another owner's file, shared drives, the folder lookup, an untrash putting a mail back in the inbox) and the kept question with a
real model or the Discord bot. The tests use stand-ins.

**What changes when you update.**

- **Drive needs you, twice.** (1) In Google Cloud, change the OAuth consent screen's scope from `.../auth/drive.file` to `.../auth/drive` (a
  restricted scope: keep the app in *Testing* with your address as a test user). (2) On the Connections page, **Connect again** under Google
  Drive: an old connection keeps its token, but Clara's Drive tools say to connect again until you do. While the app is in *Testing*, Google
  ends the connection every 7 days: connect again when the page says so. See `docs/OPERATIONS.md` and `docs/PROVIDERS.md`.
- **`/etc/clara/default-mode.toml` is yours to update** (root-owned, so the installer does not overwrite it): copy the new lines of
  `deploy/default-mode.toml` for `drive_write` (**ask**), `drive_trash` (**refuse**), `drive_restore` and `mail_restore` (**approve**).
  A class with no line in your file takes the built-in verdict, which is the same, so nothing is wrong until you do. A line of yours on
  `drive_write` or a mode's line on it no longer covers a trash: add a line on `drive_trash` if you want one.
- **Check your modes.** A mode's lines about the tools of a pack count only while that pack is ticked in the mode; with the pack unticked the
  default mode decides those tools (the lines are kept and apply again when the pack is ticked). A mode that approved a tool of a pack it does
  not switch on now follows the default mode for it until you tick the pack.
- **Deprecated, removed in the next release:** the setting `CLARA_GOOGLE_PROJECT_NUMBER` and the secret `google_picker_api_key` are still
  accepted and are ignored; unset the secret with `clara secrets unset google_picker_api_key` whenever you like.

**Drive.**

- **The whole Drive, and no Picker.** Clara lists, searches and reads any file of your Drive and creates files anywhere (in her own « Clara »
  folder unless she is given a folder). She never modifies a Google-native file (a Doc, Sheet, Slide, Form, folder, shortcut...):
  `drive_update` refuses it before any change, in every mode; creating one from text, trashing and restoring one stay allowed.
- **Restore.** New tools `drive_restore` (takes a file out of Drive's trash) and `mail_restore` (takes a message out of the Trash and puts it
  back in the inbox: `untrash`, then `INBOX` added), approved in the default mode. `drive_search` takes `trashed` and `mail_search` takes the
  folder `trash`, to find what to restore.
- **Drive's trash is a class of its own.** `drive_delete` (it only ever moved a file to the trash) is now class `drive_trash`, refused in the
  default mode; `drive_write` covers create and update only and asks. The new classes are `drive_trash`, `drive_restore` and `mail_restore`.
- `docs/THREAT-MODEL.md` now says what the default mode does with Drive, and that Clara is for you alone (no connection for anyone else).

**The kept question.**

- **A question is kept from the moment it is sent.** It is stored before the model is asked, and its answer when the turn ends: a stop
  before the first word, an error (the model fails, a timeout, a prompt that does not fit) or the server stopping leaves the question with a
  note saying why (`[This answer was interrupted: you stopped it.]`, `… the server stopped.]`, the error), and a conversation whose first
  answer is cut short keeps its first message. A model that answers nothing leaves `[This answer was interrupted: the model gave no answer.]`.
  A server killed outright (kill -9, a power cut) leaves the question alone: the next start writes its note. Automation runs, reminders,
  tasks and approval follow-ups are unchanged (they store their question and answer together, and nothing when cut before they said anything).
- **On the web site**, the conversation list shows a new conversation (with its question as the preview), or moves an old one to the top, as
  soon as the answer starts instead of when it ends; a page opened while an answer is running draws the stored question once, not twice; and
  a stop or an error before the first word leaves the question on screen with the note and **Try again**.

**The Modes page.**

- A mode's table lists only the tools it sets: the tools with no pack and those of a pack ticked in that mode. The tools of an unticked pack
  move to a read-only section, **Decided by the default mode**, with their pack and the default's verdicts, and a line of the mode about
  them says « Ignored for … » in **Other lines**. Ticking a pack approves nothing.

**Interface changes.**

- Removed: « Open files to Clara », the routes `GET /v1/connections/google/picker` and `POST /v1/connections/google/picked`, the `picker` and
  `files` fields of `google` in `GET /v1/connections` (which gains `old_scope`), and the Picker window's own page and CSP.
- `GET /v1/modes/{name}` rows have `pack` and `shown`, and `POST /v1/modes/test` says `ignored_pack`.
- `drive_search` has the argument `trashed`; the tools `drive_restore` and `mail_restore` are new (93 tools).

**Migrations.** None.

## v1.6.0 — 14/11/2026

**Modes, one kind of automation, new kinds of event, and skills.** What Clara may do is now a **mode** you choose, in place of the auto
levels and the rules; a schedule and a hook are one **automation** with a trigger you build from events and times; programs of yours,
Moodle and Auriga, feeds and GitHub's webhook can start automations; and you can add **skills**, instructions you run with `/name`
(and that Clara can run herself, scripts included, in the sandbox). Clara can sign in to Auriga again by herself if you keep your
school password, and the quarantined reader and the school pack are tighter. **Not tried on real systems when this version came out:**
the public events door (Funnel) and GitHub's webhook, the school watcher, feeds and the Auriga re-login against the real sites, and the
shape of a skill's message against a hosted model (a provider may refuse a user message right after a tool result). The tests use
stand-ins; the checks to make are in `docs/OPERATIONS.md` and `TODO.md`.

**What changes when you update.**

- **The auto levels, the rules and « Allow always » are gone** (migration 0031, which takes the automatic backup first): every level of its own
  becomes « follow », the old rules stay as unread `legacy_*` tables, and `clara mode import-legacy` prints a default mode made from them.
  The default mode is a file, `/etc/clara/default-mode.toml`, which `install.sh` puts there when none exists (root-owned: nothing the
  server runs can change it; a missing file means the built-in copy and an alert, an invalid file stops the start). Its built-in verdicts
  are what the default level 3 did. **Check the file after the update**, and use `clara mode import-legacy` if you had changed levels.
- **Schedules and hooks became automations** (migration 0032, in Python, after the backup): ids, runs, memory, Discord forums and threads
  follow; the routes `/v1/schedules*` and `/v1/triggers*` are replaced by `/v1/automations`, the console command `/triggers` by
  `/automations`, and the Discord forums are one. A script or a program that calls the old routes must change.
- **New settings, all with a safe default:** `CLARA_DEFAULT_MODE_FILE`, `CLARA_SCHOOL_POLL_SECONDS` (900), `CLARA_FEEDS_POLL_SECONDS` (1800,
  `0` never), `CLARA_EVENTS` (`off`), `CLARA_EVENTS_PORT` (8443; use 10000 if Funnel already serves another service on 8443) and
  `CLARA_EVENTS_LOCAL_PORT` (8766). **The events door is off by default**: nothing is public until you switch it on and follow
  `docs/OPERATIONS.md`, « The events door ». With it on, Funnel may publish only the events port, mapped to the door.
- **One new dependency**, `google-re2` (the filters of an automation are RE2 regular expressions). `uv sync` or the installer fetches it.
- **Approve all next** now covers any tool it is pressed on (30 minutes, this conversation), except a feed to follow and a skill that switches a
  pack on; a mode's `ask` for a booked call is no longer asked again at the due time.
- The sandbox image and the release steps do not change.

**Migrations.** 0031 `modes`, 0032 `automations` (Python), 0033 `event_sources`, 0034 `school_events`, 0035 `feeds`, 0036 `skills`,
0037 `github_webhook`. Each runs in one transaction after the automatic backup (`pre-migration-v<N>-….db`); a database newer than the code
is refused. Migrations may now be written in Python (below).

**Interface changes.** `/v1/modes` (and `/v1/modes/test`) replace `/v1/levels` and `/v1/rules*`; `mode` replaces `auto_level` on conversations,
projects and automations; `/v1/automations`, `/v1/event-sources`, `/v1/feeds*`, `/v1/skills*`, `POST /v1/events/<source>`; new console
commands `/mode`, `/sources`, `/automations`, `clara event fire`, `clara mode …`, `clara auriga forget-password`; Discord has `/skill` and loses
`/level`; `clara-chat` has `/skills`; new tools `skill_run` and `feed_follow`, and `ws_run` takes an optional `skill`.

**Docs.** `docs/DECISIONS.md` has a section for each of modes, automations, event sources, school events, feeds, skills and the events door;
`docs/THREAT-MODEL.md` has a row for each new way in; `docs/OPERATIONS.md` explains the default mode file and the events door.

**Modes replace the auto levels and the rules.**

- **Modes replace the auto levels, the rules and the tainted-turn rule** (migration 0031, which takes the automatic backup first).
  A mode is a name, a list of tool packs and, for each tool, class and target, a verdict (`approve`, `ask`, `refuse`) for a normal
  turn and another `(if tainted)`, never more permissive. A conversation's mode is its own, its schedule's or hook's, its project's,
  or the default mode. A call is decided by the floor, the local-only and chat-only limits, then the mode's verdict, then the secret
  check, which asks in every mode and which no level suspends any more. A refusal by a mode is final. The levels 0 to 5, `/level`,
  the rules and `/rules`, the `tainted_rule` switch and `/tainted off`, `auto_level_default` and `auto_level_unattended` are gone.
  Every level of its own on a conversation, a project, a schedule or a hook becomes « follow ». Routes: `/v1/modes` (and
  `/v1/modes/test`, the old rule tester) replace `/v1/levels` and `/v1/rules*`; `PUT /v1/…/{id}/mode` replaces the `…/level` routes;
  `mode` replaces `auto_level` on conversations, projects, schedules and hooks and in the body that starts a conversation or a chat.
  Only a token with the approval scope `all` makes or sets a mode: the Discord bot loses `/level` and has no command for modes.
  Deleting a mode takes the numbers of what uses it; all of it then follows the default mode.
- **The default mode is a file the server reads at start**, `CLARA_DEFAULT_MODE_FILE` (new setting, default
  `/etc/clara/default-mode.toml`, owned by root, so nothing the server runs can change it). `deploy/default-mode.toml` is what the old
  default level 3 did, and `install.sh` puts it there when none is. A missing file means the built-in copy and the new alert
  `default_mode_file`; an invalid one stops the server and names the line; `clara-server --check` reports both.
- **`clara mode import-legacy`** (and `/mode import-legacy`) prints a default mode made from your old levels, thresholds and
  rules, which migration 0031 keeps in the tables `legacy_auto_levels`, `legacy_tool_levels`, `legacy_rules` and `legacy_settings`.
  It writes nothing: read it, then install it (docs/OPERATIONS.md).
- **« Allow always » and « Refuse always » are removed** from the approval cards, `clara-chat`, `/approvals`, the Discord buttons and
  `POST /v1/approvals/{id}/decide`: no answer writes a rule any more.
- **The web site has one page for modes, « Modes »,** in place of **Auto mode** and **Rules & approvals** (the old addresses lead to it). Four tabs:
  Modes, Waiting (the requests waiting and recent ones, with their count in the rail), Test and Audit log. The Modes tab lists the default mode
  (locked: it is a file) and yours; a mode opens to its packs and a table of every tool, with « Normal turn » and « If tainted » set to
  approve, ask or refuse, and exceptions per target. Deleting a mode shows how many conversations, automations and projects use it.
- **A mode selector replaces the auto level selector** in the chat, on a project's page, and on a schedule's or a hook's card.
- **The approval cards have Allow once, Approve all next and Refuse once** (and, for a hidden file of your computer, Allow for this
  conversation). Approve all next says it is for this conversation, for 30 minutes, and its banner shows the time left, not a count of calls.
- **Approve all next covers any tool it is pressed on**, for 30 minutes (`approve_all_minutes`), with no limit of calls
  (`approve_all_calls` is gone) and no beat of the page (`PUT /v1/conversations/{id}/grants` is now `GET`, and the press takes no body).
  It answers a mode's `ask` and nothing else: not a refusal, not the secret check, and in a tainted turn only a tool whose
  `(if tainted)` verdict is `ask`.
- **A booked call is no longer asked again at the due time by a mode's `ask`;** a mode that now refuses it, the floor and the
  local-only rule still stop it.

**One kind of automation.**

- **One kind of automation.** A schedule (at a time) and a hook (when something happens) are one **automation**: one list, one API
  (`/v1/automations`, replacing `/v1/schedules*` and `/v1/triggers*`), one console command (`/automations`, replacing `/triggers`),
  one memory (`automation:<id>`) and one Discord forum. Schema version 32 converts the ones that exist, after the automatic backup:
  a schedule keeps its id, a hook gets the highest schedule id plus its own (`legacy_ids` keeps the old and the new), their runs,
  memory, Discord forums and threads, mode, retention and conversations follow, and the old tables stay as `legacy_*` copies.
  The Automation page is one list and one form for both (below); the old routes `/v1/schedules*` and `/v1/triggers*` are gone.
- **The Automation page is rebuilt.** One list (name, the trigger in one line, the next time or the kinds of event, the last run and its
  status, and the buttons Test, Run now, Edit, Pause, Runs, Memory, Delete, Close) and one form: what Clara does, **When: it starts a run
  when any of these happens** (a tree editor: **+ Event** with a regular expression per condition, « must not match » and
  « case-sensitive » ticks and **+ condition**; **+ Time** with a date, a window or a cron expression; **+ All of group**, one event with
  conditions of time, which refuses a second event on the spot), tools and project, the result (**Show in history**), and an
  **Advanced** fold (what to do with a missed time, an overlap, the pace, cleaning up). A trigger that is deeper than the editor draws
  is shown in words and kept as it is.
- **Test, per node.** A dialog on each automation tests the trigger on a stored event or on a moment and shows, node by node, whether it
  holds and why, whether a run would start, the message Clara would receive, the tools and whether the run is tainted.
- **The rail groups the conversations of the automations under « Automations »** (the groups « Schedules » and « Hooks » are one).
- **A run started by an instant no longer waits behind a backlog of events.** Runs started by events take two places at once as before;
  runs started by a cron instant, a date or *Run now* have a place of their own, so a long mail backlog cannot delay a 09:00 run.
- **Filters are regular expressions, on the RE2 engine** (`google-re2`, a new dependency): a match is a search anywhere in the field,
  not case-sensitive unless ticked, with a « must not match » tick for each field. RE2 runs in linear time, so a subject written by a
  stranger cannot make a pattern run for ever; a pattern with a lookahead or a back-reference is refused when saved, with the engine's
  message. The five operators are gone; the migration turned each stored filter into escaped expressions that match the same text.
- **Triggers combine in a tree of AND and OR.** A trigger is made of events (a mail, a push, a pull request), instants (`cron`, with the
  full five-field syntax and `L` for the last day of the month, and `once`, a date) and conditions of time (`window`, from HH:MM to
  HH:MM on chosen weekdays, which may cross midnight; or a cron used as a window to the minute). An AND holds at most one event; two
  events are joined with OR. An event outside the window of an AND is recorded as skipped, visible in the history, and starts no run.
  A cron expression runs in the time zone of the automation.
- **A run is tainted by what started it, and has the tools of what started it.** A mail, a push or a pull request taints the run from its
  first word, as before; a cron instant, a date and *Run now* do not. With no tools or packs listed a run has the read tools of its event
  and `notify`, and `notify` alone for an instant.
- **« Where the result goes » is gone.** Every run sends the short notification to every client, Discord included; **Show in history**
  makes the Discord forum thread with the whole answer, which you answer. `discord` and `both` became Show in history, the four values
  became the notification, and `announce` now applies to every automation.
- **One `catch_up`** (`all`, `latest`, `digest`, `skip`) for what was missed (a schedule's `missed`, a hook's `catch_up`): a missed instant is
  worked out again from its cron expression and the place the automation had reached; an event is dated from when it happened. Defaults
  follow the trigger (what a hook or a schedule did).
- **The Test dry run says, for a stored event, a sample or a moment, whether each branch of the trigger holds, and why.**
  `automation_create` and `automation_update` take one `when` argument (the tree as JSON), checked by the same code as the API; the request
  shows the trigger in words on one line.
- **Migrations may be written in Python** (`NNNN_name.py` with `migrate(connection)`): same numbering, same backup, same transaction as the SQL
  ones; a failure leaves the database at the version it had.
- **An address inside an event is no longer one you wrote** (every kind of event: a feed item, a mail, a GitHub text, a source). In a run
  an automation started, only the addresses of the automation's own prompt and documents are read by `web_fetch` without asking; one in the
  `<event>` block asks in a tainted run, and so does one in what the server said earlier in the run's conversation. A message you type is
  unchanged. The `feed_follow` card no longer offers « Approve all next » (`POST /v1/approvals/{id}/grant` answers 422 for it).

**Event sources, and a public door for events.**

- **Event sources: programs of yours can tell Clara something happened.** An event source is a record you make (`POST /v1/event-sources`):
  a name (the slug of its kind `custom.<name>`), the fields an event may carry (text or yes/no, 12 at most), and a **secret** held in the
  encrypted store (`event_source_<id>`, shown once, never listed). A program calls `POST /v1/events/<id>` with `Authorization: Bearer
  <secret>` and a JSON body (at most 64 KB); the event is stored once by its key and matched against every automation like a mail or a
  push. The address has 128 random bits: **an address nobody was given is a plain 404** that reads no secret, counts nothing and logs
  nothing; a wrong secret is a 401 with no detail, counted per source, and ten in a minute block that source for a minute; a source takes 60
  events a minute and 1,000 waiting for a run. The secret opens only its own address, no API token opens it, and the path is the only
  one the authentication middleware lets through. Schema version 33 adds the table `event_sources`; **this opens no public door** (the
  second listener and Funnel come later).
- **A source's kind exists while its record does.** `custom.<name>` is accepted in a trigger (the API, `/automations`, Clara's tools) while
  the source exists and refused after; an automation that waits for a revoked source stays, says « a source that was revoked » and never
  fires. A run it starts has `notify` alone unless the automation lists tools. `automation_list` names the sources that exist.
- **Trusted sources.** The events of a source you did not trust taint the run from its first word, as GitHub events do; a **trusted**
  source's do not. Only a token that may answer every request makes, trusts, rotates or revokes a source (a script and the Discord bot
  cannot, and Clara has no tool for it), and a source whose proof is not a bearer secret can never be trusted.
- **Local callers.** `clara event fire <source> [field=value …]` and `/sources fire` fire an event with your API token through
  `POST /v1/event-sources/{source}/fire` (no secret needed), stored and handled like the public route's. `GET /v1/event-sources`
  and `GET /v1/event-sources/{source}/events` list the sources and their latest events; the *Test* dry run works on a stored event of a source.
  Firing an event of a **trusted** source this way takes a token that may answer every request (a script or the Discord bot gets a 403).
- **A source keeps at most 5,000 events.** Past that the oldest ones that no queued or running run holds are deleted as a new event is
  stored (the same transaction); a deleted event's key can be sent again as a new event.
- **The Automation page has two tabs: Automations and Event sources** (`#/automation?tab=sources`). The new tab has a card per source with
  its address as a full URL (**Copy**), its fields, the time of its last event, the events kept and waiting, a note for wrong secrets,
  and **Send a test event**, **Latest events**, **New secret** and **Revoke**. **New source** takes a name and the fields (the server's
  rules are checked on the page). The Automations tab is as it was.
- **The address and the secret of a new source are shown once**, in a panel that stays until you press **I have copied them**, with a
  `curl` example made with the real address and `<secret>` in the place of the secret (it is in no second place, and goes with the panel).
  **New secret** shows its new one the same way.
- **A Trusted box on each card**, in the warning colours: ticking asks first and repeats that the events of a source do not taint a run;
  disabled for a token that cannot answer everything and for a source that can never be trusted.
- **Send a test event is a real event:** it is stored and any automation that waits for the source may start a run; the dialog says so.
- **An automation that waits for a revoked source says so** on its row and in its form, with a *Source revoked* tag, and the form
  asks for another event or the branch removed before it saves.
- **The events door: one public door for events, off by default.** New setting `CLARA_EVENTS` (`off`, `on`): with `on` Clara starts a
  **second listener** on `127.0.0.1` (`CLARA_EVENTS_LOCAL_PORT`, 8766), in the same process and with the same services, that serves
  `POST /v1/events/<source id>` and **nothing else** (every other path is a bare 404, every other method a bare 405: no site, no console, no
  other route, no docs, no token or cookie logic, no forwarded header), and publishes it with **Tailscale Funnel** on `CLARA_EVENTS_PORT`
  (new, 8443 or 10000, not the port of `tailscale serve`). With `CLARA_EVENTS=off` nothing changes: no second listener, no new command.
  The door takes the route's own limits (64 KB, 60 events a minute, 1,000 waiting, 5,000 kept, wrong proofs counted per source id and never
  per address) and adds its own: 64 connections at once, a 15-second deadline per request (uvicorn has none), 2-second keep-alive, no
  `Server` header, no access log and no traffic-log line. A port that is taken is a start-up error that names it.
- **The Funnel guard changes, it does not go.** With the door on, Funnel is allowed on exactly one port, `CLARA_EVENTS_PORT`, and only while
  it maps `/` to the door and to nothing else; on Clara's own port, on that port mapped elsewhere, or on any other port that maps to her
  main listener or to the door, she refuses to start or turns it off and raises the `funnel` alert, as she did for her own port. Clara
  makes the mapping herself (`tailscale funnel --bg --https=<port> http://127.0.0.1:<local port>`), re-checks it every minute, removes only
  that mapping when she stops (`tailscale funnel --https=<port> off`; never `funnel reset`, never another port), and raises the new **`events`
  alert** when Tailscale refuses (add `funnel` to the `nodeAttrs` of your tailnet policy); the listener then stays on 127.0.0.1.
  `GET /v1/admin/status` has `events_door`, `/status` and `clara doctor` say the same.
- **GitHub's webhook is an event source.** `POST /v1/event-sources` takes `{"kind": "github", "repo": "owner/name"}` (an optional `name`):
  proof `github_hmac`, no fields, never trusted; the answer has the `address`, the `public_url` (when the door is published) and the secret,
  shown once, which you paste in the repository's webhook settings with `application/json`. The delivery is checked by its
  **`X-Hub-Signature-256`** (HMAC-SHA256 of the raw body, constant time, before anything is read); a wrong one is a 401 counted against that
  source. `push` and `pull_request` become **`github.push` and `github.pull_request` with the same fields as the poll's** (one automation
  works with either), the delivery id is the key (a redelivery is a `200 duplicate`), `ping` is answered, anything else is ignored, a
  delivery for another repository is a 422, and the answer is sent once the event is stored, before anything runs. **A push over 64 KB is
  refused (413).** **A repository that has a webhook is not polled**; revoking the webhook resumes the poll from that moment.
  `GET /v1/connections` marks such a repository `webhook`. Schema version 37 adds the `repo` column and the check on `proof`.
- **The web client makes GitHub webhooks and shows the door.** On the *Event sources* tab, **New source** asks first: *A program of mine* (as
  before) or *A GitHub repository (webhook)*, one field, `owner/name`, checked on the spot and suggested from the Connections page. The
  panel shown once gives the **Payload URL** (or a warning, in the warning colours, that the door is not public yet), the secret in its own
  field only, and the steps for GitHub's *Add webhook* (content type `application/json`, **Pushes** and **Pull requests**), with the 64 KB
  note. A GitHub source's card names the repository and its two kinds, shows its public URL and its signature proof, and has no Trusted
  box and no test event (*Redeliver* in GitHub is the test); **Revoke** says that the poll of the repository resumes.
- **A line for the events door at the top of the Event sources tab**, read-only: off, on and not public (with the reason), or public at its
  address, with the steps to turn it on. The Connections page tags a repository that has a webhook « webhook: poll off ».
- **Not tried on a real Funnel, a real GitHub or a TCP port** (stand-ins, and uvicorn on a UNIX socket in the tests): the live check is in
  `docs/OPERATIONS.md`, « The events door ».

**School events and feeds.**

- **School events: an automation can wait for something at Moodle or Auriga.** Six new kinds: `moodle.quiz_opens` and
  `moodle.quiz_closes` (`course`, `quiz`, `opens`, `closes`), `moodle.activity_added` (`course`, `section`, `name`, `type`),
  `moodle.grade_posted` (`course`, `item`, `grade`, `range`), `auriga.grade_posted` (`code`, `title`, `value`, `kind`) and
  `auriga.planning_changed` (`date`, `title`, `change`, `details`). Neither site can call Clara, so a watcher looks, with your own tokens and
  only to read, every **`CLARA_SCHOOL_POLL_SECONDS`** (new, 900; `0` never; 60 at least), only while an enabled automation waits for one of
  the kinds, one pass per site and call after call. The first look only notes where things stand, so a new automation never replays
  history. Schema version 34 adds `school_cursors`; it keeps no grade, only a hash of each grade line.
- **A quiz opens or closes at its time.** The event is stored when the time the site gave has come, dated that time, not when the watcher
  saw it; a time that passed in a long gap is found once, late (a backlog for `catch_up`). A quiz that was moved opens at its new time.
- **A change of planning is told in words.** An Auriga class that moved, changed room or teachers, is new, or disappeared is an event
  (`change`: `moved`, `room`, `teachers`, `added`, `cancelled`), with what it was and what it is in one line; a title written otherwise is
  not a change. It looks at the next 28 days.
- **Every school event is tainted.** Course names, grade comments and teachers' names are written by other people, so a run an event starts is
  tainted from its first word and has only the read tools of its kind (`school_calendar`, `school_grades`, `moodle_courses`,
  `moodle_files`) and `notify` by default. Reading the sites with the tools still does not taint a turn.
- **A site that is not connected or whose sign-in lapsed is skipped without a second alert,** and the watcher never signs in again by
  itself: the one try the kept Auriga password gets per lapse is not spent by it. Another failure is logged once and tried at the next poll,
  and a failing site does not stop the other.
- **The Automation page says « Nothing to look at »** for an automation on school events when neither Moodle nor Auriga is connected, and
  « School polling is off » when `CLARA_SCHOOL_POLL_SECONDS` is `0`. `GET /v1/connections` carries `school.poll_seconds`.
- **Feeds: an automation can wait for a new item of a feed.** A new kind, `feed.item` (`feed`, `title`, `author`, `link`, `summary`, all
  text), for what GitHub and school do not cover: a YouTube channel, a blog, a podcast, arXiv (RSS 2.0, RSS 1.0 and Atom). A feed is a record you
  add (at most 50): **`POST /v1/feeds/find`** shows the feed found at the address of a feed or of a page, its title and its latest five
  items, and stores nothing; **`POST /v1/feeds`** adds it; `GET /v1/feeds` lists (any token) and `DELETE /v1/feeds/{id}` removes. Clara finds
  the feed **once, when you add it**, and keeps its address: the page's `<link rel="alternate">`, a YouTube channel's id, and a few well-known
  paths only when the page names none. Looking and changing need a token that may answer every request. Schema version 35 adds `feeds`.
- **A poll every `CLARA_FEEDS_POLL_SECONDS`** (new, 1800; `0` never; 60 at least), only while an enabled automation waits for `feed.item`,
  one feed at a time, with `If-None-Match` and `If-Modified-Since` (a 304 changes nothing). The first look only notes where the feed
  stands; an item is new when its guid (else its link, else a hash of its title and date) was not seen; an item dated before the first look is
  not news; at most 20 events from a feed in a poll. A feed that fails says why in fixed words and is tried again; no alert.
- **A feed is read as a stranger's document.** Every address goes through the guard of `web_fetch` (public addresses only, redirects
  checked, size and time capped: its loop is now `Web.get`, and `web_fetch` also gets a limit of 60 seconds for a whole answer). The XML
  is read with no entity expanded: a document with a DOCTYPE, more than 100,000 elements or 20 levels, or over 2 MB is refused. Titles,
  authors, links and summaries are cut and cleaned, and nothing in a feed is ever fetched.
- **Clara may propose a feed from a chat.** The new tool `feed_follow` (pack Automations, chats only, off by default) makes a request that
  shows the feed she found, its address and its latest titles, so a page cannot make her follow something you did not see. The new class
  `feed_follow` asks in the default mode also after untrusted content, a local-only conversation refuses it, and what is followed is the
  feed the request showed. She has no tool to remove or list feeds. A feed event is tainted: its run has `notify`, `web_fetch` and `web_search`
  unless the automation lists more.
- **The Automation page has a third tab, Feeds** (`#/automation?tab=feeds`). One input takes the address of a feed or of a page (a YouTube
  channel, a blog); **Find** shows a preview, storing nothing: the feed's title, its real address (« Found at » when it is not the one you
  pasted) and its latest items; **Follow** stores the feed found, **Cancel** drops the preview. The list shows each feed with its address,
  « checked 12 min ago » or « not checked yet », « N new today », « waits for an automation » when none waits for it, the fixed words of its last
  error, and **Remove** (it asks first). What a feed wrote is shown as plain text, never as a link. A token without the approval scope `all`
  can read the list only. The banner « Nothing to look at » now covers feeds (no feed is followed), with a link to the tab.
- **The `feed_follow` request reads as it is written** (its title, address and latest items on separate lines) and the chat's tool line
  says « Followed a feed ».

**Skills.**

- **Skills: instructions you add, run from a chat command** (the server; the page of the skills and the `/` menu are the last item below). A **skill** is a
  folder with a `SKILL.md` (frontmatter and instructions, the format of Claude Code) that you add by pasting the text or sending a zip.
  **`POST /v1/skills/preview`** reads it and stores nothing (the files with their size and kind, the text of `SKILL.md`, the warnings, every
  problem); **`POST /v1/skills`** reads it again and stores it (`scope`: global, or reserved for projects; `replace` to add it again under
  its name); `GET /v1/skills` (`?project=<id>|none` for the skills of one conversation), `GET /v1/skills/{name}`,
  `GET /v1/skills/{name}/status` (the packs it needs, on or off in a conversation) and `DELETE /v1/skills/{name}`. Only a token that may
  answer every request previews, adds, replaces or removes one: a script and the Discord bot get 403, and Clara has no tool for skills. At most
  30 skills of 1 MB each (`SKILL.md` 100 KB, 50 files). Schema version 36 adds `skills`, `skill_projects` and `skill_files`, so the skills are in
  the backups.
- **A skill is text, and grants no right.** Only `SKILL.md` is read; the other files are stored as bytes and never run, served or put in a
  prompt. `allowed-tools` is ignored (the gate still decides every call by the conversation's mode), the frontmatter's own field `packs`
  lists the packs the skill needs (shown, never switched on by the server), and `name` cannot be a command of the terminal, Discord or the
  console. The frontmatter is read as a strict subset of YAML, and a line that is not in it is refused by its number.
- **A zip is read as a hostile document:** a symbolic link or special entry, an absolute path, `..`, an encrypted entry and two paths that are the
  same once normalised are refused; the bytes are counted as they are unpacked, not the sizes in the headers; the archive, the entries and the
  total are capped.
- **`/name arguments` in a chat runs a skill.** The server (every client of `/v1/chat`) replaces the message by the skill's instructions,
  `$ARGUMENTS` and `$1` to `$9` filled in (arguments go on a last line when the text has no `$ARGUMENTS`), up to 120,000 bytes. Only a skill
  visible to the conversation's project is run: one reserved for another project, an unknown word and a reserved name are plain text. The
  expansion is your own text, not outside content: it does not taint the turn. The stored question shows what you typed:
  `GET /v1/conversations/{id}/messages` gives it as `shown`, and the conversation list's `preview` and the Discord mirror show it too.
- **A summary names the skills that were run** (« Skills run in this conversation: review-pr, weekly-report »), written by the server from
  the stored commands; the text of a skill is not kept in the summary.
- **Skills on the web site.** A **Skills** page in Settings, next to Modes: your skills (name, description, the packs each needs, where it
  applies, files and size, **Delete**), and **Add a skill** by pasting a `SKILL.md` or sending a zip, always through a **preview** (every file
  with its text, the text of `SKILL.md`, the warnings and problems, whether it replaces a skill) before anything is added, and a choice of
  **Everywhere** or **only in these projects**. In a chat, typing `/` at the start of the box opens a menu of the skills the conversation can
  run (Up and Down, Enter or Tab to choose, Escape to close), and once the first word is a skill a line under the box shows its arguments and
  the packs it needs: a click on an off pack switches it on for the conversation (the server never does). A skill command is shown in the
  history as you typed it, and **Edit** and **Ask again** send it again as typed.
- **The terminal runs skills.** In `clara-chat`, `/name arguments` sends a skill of the conversation as typed (the server expands it), `/skills`
  lists the skills one line each, and Tab completes the commands and the skill names where `readline` exists (not on Windows). A terminal
  command always wins over a skill, and a list that cannot be read only means no skill is offered.
- **Clara runs a skill herself: `skill_run(name, arguments)`.** A 91st tool, in no pack, offered only in a chat (never in an automation, a reminder or
  a follow-up) that has a skill she may run; every skill visible to the conversation's project, except one with `disable-model-invocation: true`
  (refused plainly) and one reserved for another project (it does not exist for her). The instructions are put in the conversation **as a
  message** (a user row right after her tool results, `shown` « Clara ran /name arguments »), not as a tool result, so they stay when the older
  results are left out; the text is your words and does not taint. **Two new action classes**: `skill_run` (approved, **asks after untrusted
  content**, target `skill:<name>`) and `skill_pack` (when a pack the skill names is off and can be used: **always asks**, names the skill and
  the pack, never covered by « Approve all next »; allowing it switches the pack on for the conversation and its tools are offered in the same
  turn). Both requests show the arguments whole (at most 1,500 characters). A pack that is off and cannot be used (no mailbox) asks nothing and the
  result says why. A line of a mode may name one skill (`skill:review-pr`, a glob works). `/etc/clara/default-mode.toml` needs no edit (a class it has
  no line for takes the built-in one); `deploy/default-mode.toml` has the two new lines. Her list of skills (name, argument hint, description cut to
  160 characters, sorted, at most 4,000 characters) is a block of her context, never of the persona. A summary names the skills she ran. A request
  answered after its turn ended still leaves the instructions in the conversation. No migration; no new setting.
- **The web site shows a skill Clara ran as a line.** Her call of `skill_run` is a line of the run of calls (« Ran the skill review-pr », with the
  same tags as any call when it was refused, failed or is waiting for permission; opened, it shows her arguments). The instructions she was
  given are not drawn: no « You » bubble, no Edit or Ask again, and the answer after them stays in her reply under the question that was asked. The
  two requests keep the line break before « Arguments: … » and a long argument wraps; there is no « Approve all next » on a request to switch a pack on.
- **The scripts of a skill run in the sandbox.** `ws_run` has a new optional parameter `skill` (the name of a skill Clara may run): the skill's files, `SKILL.md` included, are mounted read-only at `/skill` (`ro,noexec,nosuid,nodev`, so a script goes through an interpreter: `bash /skill/scripts/check.sh`) beside the workspace, which stays the only writable mount. The classes are still `run` and `run_network`, with the new target `skill:<name>` (a mode line can name one skill; it never covers the network). A skill never gets the network by itself: `network: true` and its card are the only way. The files are written from the database into a temporary folder for that run and removed when it ends, whatever way it ends; the run's log has a `# skill:` line. No new tool, no migration. Scripts run only then: not on `/name` or `skill_run`. A line of a mode that names a skill is now judged on the skill alone, not on the folder a run works in, and a refusal of the mode for the same run (its folder, its class) always stands, whatever such a line says. The skill's folder is private to the user (0700, 0600).
- **Skills on Discord: `/skill`.** One command with `name` (suggested as you type, from the skills of the conversation's project) and `arguments`
  (optional): it sends `/<name> <arguments>` to the conversation of the thread you are in, as if you had typed it, and the answer comes in the
  thread. The server expands it; a skill added later needs no new registration; typing `/name arguments` as plain text still works.

**Moodle and Auriga: sign-in, grades, documents.**

- **Clara can sign in to Auriga again by herself, if you keep your school password.** After a good `clara auriga connect`, it asks « Keep your
  school email and password so Clara can sign in again by herself? » (email in the open, password hidden; both encrypted in the secrets
  `auriga_email` and `auriga_password`, never shown again). When Keycloak refuses the refresh token, Clara signs in again alone, the way the
  student app Chrysalide does (Keycloak's own login form, posted once; the redirect is read, not followed; it takes 30 seconds at most and
  talks only to Keycloak), and the call that asked goes on. **Once per lapse:** if that fails (a changed password, an extra step, an error),
  there is no other fallback and no second try: the `auriga` alert says why and Auriga stays off until you sign in yourself. The password is
  set only at that hidden prompt, and removed by `clara auriga forget-password`, `clara auriga disconnect`, **Disconnect**, or
  `/school forget-password` (a token that may answer every request). Nothing shows it back: `/school` says only « school password kept » or
  « not kept ». The threat model has a row for it (it is a bigger secret than a token). Tested against stand-ins only: the real Keycloak
  was not asked by this code. No migration.

**Moodle and Auriga, after the first real use (2026-11-11).** No new tool, route, setting or migration; `POST /v1/connections/auriga/finish`
answers one more field, `lapses`.

- **Synthèse grades are shown.** Every line used to read « (no average yet) »: the value was read from the wrong cell. A line shows the
  final average; when there is none yet, the average before the RATT retake, with a label that says so; when both are empty, « (no average
  yet) ». A mark that is not a number (AB) is quoted, and the result of `school_grades` says it must not be interpreted.
- **The Auriga sign-in says when it lapses.** It ends on a fixed date about a day after you sign in, and using it does not push that back.
  `clara auriga connect`, `/school` and the Connections answer now say « lapses on <date> » (read from the token); « until it has been idle
  for a month » was wrong. Nothing warns you before the date. Clara can now sign in again alone, if you keep your school password (above).
- **Teachers, titles and exams in the calendar.** The teachers of a class are shown; an entry with no pedagogical unit has a title (no more
  « (untitled) »); an exam is recognised by its activity type, so the `[exam]` mark appears; the kind is the long caption (« Travaux dirigés »).
- **A quiz close is shown once.** Moodle's Timeline already carries it: the list of quizzes now adds only the opening.
- **Moodle text is clean.** Names and grade cells no longer show `{mlang}` blocks, `&amp;` or links: every language of a block is kept, joined
  with « / », tags are dropped and entities are read.
- **The course list is honest.** « 0% done » is shown only for a course that tracks its progress, and the result says how many courses are
  hidden from Moodle's overview (they are in none of the in-progress, past and future lists; `all` marks them).
- **A strange answer is no longer read as « nothing ».** A site answer that is not the shape expected is an error, not « no courses » or an
  empty calendar; what was left out (a line, a row, a planning entry that could not be read, pages not read) is counted in a note before the
  lines; one odd planning entry no longer blanks the whole Auriga calendar; a missing page count no longer stops the grades after one page.
- **Smaller fixes:** a pasted Auriga address that cannot be read gives a message, not a server error; a parameter can no longer replace the
  Moodle function that was checked; a call that worked no longer clears the alert of a sign-in marked as lapsed; the school year takes ASCII
  digits only; `moodle_file_save` takes its file id as text and its error notes no longer end with two periods; the request to save a Moodle
  document names the document, as a mail's and a Drive file's do, and shows the path as it will be written; the reconnect text has no backticks;
  Moodle entries outside the period asked for are not shown.
- **A Moodle document can no longer pass for a lapsed sign-in.** Only a small JSON answer to a download (4 KB at most, typed as JSON) is
  read as Moodle's error. A file whose bytes are the `invalidtoken` answer is saved as a document: it no longer marks the sign-in as lapsed
  or raises the `moodle` alert.
- **A document has limits on time, memory and pages.** A download takes 120 seconds at most (past that nothing is saved); the text part of
  a Word file may unpack to 10 MB at most (it was 30 MB, and a 29 MB one took 750 MB of memory); a PDF is read up to 500 pages. A Word file
  or a PDF over its limit is saved without its text copy, and the answer says which limit it met. The Word and PDF limits apply to every
  file Clara reads (attachments, project files, mail and Drive files, fetched pages), so a PDF of more than 500 pages is refused there too.
- **Clara is told not to store text quoted from the school sites with `remember`** (a course name, an assignment title, a file name, a
  grade comment, a teacher name): she writes the fact in her own words. It is a rule of the prompt while the Moodle/Auriga pack is on,
  not a gate.
- **The threat model has a row for the school sites** (Moodle and Auriga): what a hostile course text or document can do, and what
  holds.

**The quarantined reader and the settings.**

- **The reader no longer quotes a hostile text.** When the quarantined reader says that a text is addressed to an AI, any run of
  about 30 characters that its answer or its facts copied from the text is removed. A question such as « the lines that contain
  X » can no longer make it print a hostile line or the address an order asks to write. A report that does not flag the text is
  left as it is.
- **An item of a list cannot forge another.** A `[number]`, or the id of an item, written inside the text of a search result, a
  mail or a hook event is removed before the list reaches the reader, so it cannot take the place of the next item's id.
- **`ws_search` gives no number of matches for a file that came from outside.** It says the file is marked and sends you to
  `ws_read` (the reader's report); it shows no line and no count, so the hidden text cannot be probed one query at a time.
- **The text cleaner removes more hidden characters:** the C1 controls (U+0080 to U+009F), the Arabic letter mark, the Hangul,
  Khmer and Mongolian fillers and selectors, the rest of the invisible format characters, the variation selectors (not the emoji
  one, U+FE0F) and the whole Unicode tag block. French accents, CJK, Arabic, Hebrew, Devanagari and emoji sequences are unchanged.
- **The threat model now says what a mail trash does.** The default mode asks for it, in every turn; a mode that approves it runs it even after a mail was read (a trashed mail can be taken back from the Trash). The gate is unchanged: only the sentence was wrong.
- **A failed read says why, and says when not to try again.** When the quarantined reader cannot read, the tool now gives the
  provider's id, the HTTP status and a short phrase (`HTTP 404 from opencode-go: the model was not found`), never what the
  provider answered. A wrong or unknown model, a refused key or any other lasting refusal says that trying again is useless and
  names `reader_model`; a passing one (a limit, a busy provider, a timeout) says it may work later, and not to loop.
- **A new alert, `reader`, while the reader's model fails.** It shows on the Admin page and in `#alerts`, names the status and
  the setting to check, repeats at most every 6 hours, and ends with the next good read.
- **`reader_model` and `reader_max_chars` are checked when you save them.** A model must be `provider:model` with both parts
  filled (or empty); `opencode-go:`, `:model`, a list and `null` are refused, for `default_model`, `upkeep_model` and `fallbacks`
  too. The size must be a whole number from 1,000 to 400,000. A refusal names the setting, the rule and an example.
- **The Admin page says what happens when you change a setting.** A value that is not JSON, or that is refused, is shown in the
  dialog (which stays open on what you typed) instead of the browser's raw error, and a good save says so. The size's description
  now gives its range and its default.
- **A very long line can be read to its end.** A text with a line longer than the reader's window (a minified file, one huge
  paragraph) is numbered in pieces, so `start_line` goes on inside it; the report says so. A cut that has no line to go on from
  says that too.
- **A setting typed as invalid JSON keeps the dialog open with a message.** The dialog used to close on its own and save nothing, so
  the « Not saved. That is not JSON » line never showed. The dialog now stays open on what was typed.

**The chat and the web site.**

- **The chat shows when a conversation read outside content:** an **Outside content** tag in the header (**Outside** on a phone), with
  the sentence « Anything that writes outside Clara asks first » (a hover, or a tap on a phone). `GET /v1/conversations/{id}` has a new field,
  `tainted`.
- **A call that did not go as asked says so before it is opened:** a refused, failed, skipped or waiting tool call has a tag on its line
  and no longer reads « Saved… »; a run counts them. A reader's `WARNING:` line is no longer cut off at the bottom of a long result.
- **The mail tools have readable names** on the chat's tool lines.
- **The alert badge goes away when the alert is resolved:** the web site now receives the `alert_resolved` event (it was for the
  Discord bot only).
- **The « Waiting for you » badge and the waiting list follow a card that a chat waits on at once**, not a minute later (the web
  site is told of the request when the chat asks).
- **An error toast no longer covers the box you write in on a phone** (it sits at the top of the screen).
- **Connections:** a form that fails writes its error under it, tied to its field; a long account address is cut with an ellipsis;
  after **Connect** on Moodle or Auriga the focus goes to the section's button; the Auriga card and its « connected » message say when the
  sign-in lapses, when the server sends it.
- **The Library says when it shows the raw text of a file that came from outside.**

## v1.5.1 — 04/11/2026

**Booked calls reach the runs of automations.** The **Booked calls** pack (`deferred_book`, `deferred_list`, `deferred_cancel`)
was offered in a chat only. A schedule or a hook can now have it, so Clara can book a tool call to run later from an automation
run too. A small release: no new tool, route, setting or migration.

**What changes:**

- **A schedule lists the pack:** **Booked calls** is among the packs you can give a schedule. It is off in every run until it
  is listed.
- **A hook gets the pack from its allow-list:** when the list names `deferred_book`, `deferred_list` or `deferred_cancel`, or a
  pattern that matches them. A hook's default list (the read tools of its kind and `notify`) does not include them.
- **A run does not wait for your answer:** the request for `deferred_book` is stored and pushed to your clients like any other
  request of an unattended run. It shows the whole call and its date, and the call is booked only when you allow it (a request
  expires after 24 hours; a conversation may have 10 waiting). Nothing changed in the gate.
- **The same care as in a chat, and a little more:** a run that read a mail or a page is a tainted turn, so its booking asks
  whatever a rule says; the unattended level asks too and refuses below level 2. A run that read a hostile message can put a
  request to book a call in front of you, so read the whole call before you allow it. At the last auto level the booking runs
  without asking, as in a chat.
- **What did not change:** a booked call still cannot book another one, and the **Automations** pack is still never given to a run.
  The `at` of a booking is read in the time zone of the chat or of the schedule.

**What changes when you update:** nothing, until you list **Booked calls** in a schedule or name a `deferred_*` tool in a
hook's allow-list. No existing automation is given the pack.

**Interface changes:** none. The tool count is unchanged (89), with no new route, event, setting, secret, alert or command.

**Migrations:** none.

**Docs:** [DECISIONS.md](docs/DECISIONS.md) (« The runs of automations may have the pack too », which changes the choice of
31/10 that made the pack chat-only) and [FEATURES.md](FEATURES.md) (*Booked calls*).

## v1.5.0 — 03/11/2026

**Clara reaches your school, hands files over, and Discord stays tidy.** Moodle and Auriga (EPITA) can be read by Clara, read
only. A new tool, `present`, hands a file over as a card under her answer. The Discord channels no longer keep what stopped being
true: settled requests, ended alerts and lines whose thread is gone are deleted. GitHub becomes a pack, as Mail is. A run of an
automation shows Discord only where it came from. **The Moodle/Auriga pack had not been tried against the real sites when this version
came out** (see below); it was on 2026-11-11, and what that found is fixed under v1.6.0.

**Moodle and Auriga, read only.**

- **A pack of five tools, « Moodle/Auriga »:** `school_calendar` (Auriga's classes, tutorials and exams with room and teacher,
  Moodle's assignments, activities and quizzes; 92 days at most, 7 by default), `school_grades` (Auriga's grades of a school year,
  or Moodle's grades of one course), `moodle_courses`, `moodle_files` and `moodle_file_save`. Switch it on per conversation in the
  « + » menu, as Mail; it is offered in a chat and in the packs of a schedule, only while a site is connected, never in a
  local-only conversation.
- **Signing in, once, in a browser:** on the Connections page (two new cards), or `clara moodle connect` and `clara auriga connect`.
  Moodle has no password form, so you open the page of its mobile app signed in and paste the `moodlemobile://token=…` link back;
  Auriga is signed in through its Keycloak and you paste back the address of the blank page you land on. No password is kept. Clara
  keeps the Moodle token only if Moodle accepts it, and renews Auriga's sign-in herself. `/school` shows who is connected and
  whether a sign-in lapsed, and forgets a token.
- **Read only, on purpose:** Moodle's token has all your rights there and cannot be made read-only, so Clara calls seven read
  functions and nothing else, and sends the token only to `moodle.epita.fr` (a redirect is not followed). Nothing is written to
  either site. A Moodle document is saved to the workspace, never over an existing file, with a text copy beside a PDF or a Word
  file.
- **A lapsed sign-in is said, not hidden:** the connection is marked « sign in again », the alert `moodle` or `auriga` is
  raised, and the tools say how to sign in again.
- **Reading these sites does not taint the turn** (your choice, unlike Mail, GitHub and Drive): their text reaches the
  conversation as written, with no quarantined reader.
- **Not tried live when it came out (tried on 2026-11-11, see v1.6.0):** the tests ran against stand-ins built from what was read of the two sites on 1 and 2 November. The shapes
  Auriga's planning and grades answers have are the likeliest to differ; a line that does not fit is left out, so a wrong guess
  shows as missing lines, not as a crash. The first real use is the check; [TODO.md](TODO.md) lists what to look at.

**Handing a file over: `present`.**

- Clara calls `present` with a workspace path, `vault:<note>` (the second brain, once open in the conversation) or `drive:<id>`,
  and you get a **card** at the end of her answer: name, folder and size, **See in the workspace** (or the vault) and
  **Download**; a Drive file is an **Open in Drive** link and nothing is downloaded through the server. At most 5 cards an answer.
- She may present the files she wrote in the conversation; any other workspace file only when the **Files created** pack is on.
- The file is not read: the model gets one line, and presenting does not taint the conversation. A file that came from outside
  (a mail attachment, what a script fetched) carries a « from outside » tag until you trust it.
- The card is found again when you open the conversation, and follows an answer that is edited, tried again or switched to
  another version. Discord shows a line `📎 <reference>` under the answer and uploads nothing.
- **A file she writes no longer shows a card by itself:** the web site used to draw an Open / Copy / Download card when Clara wrote a
  note under `notes/`, gone after a reload. The side panel still lists what she wrote, and her persona now tells her to call
  `present` to hand a file over.

**Clean Discord channels.**

- **`#approval`** holds only the requests that wait: a request that is answered or expires is deleted from the channel. A button
  answer deletes its card at once.
- **`#alerts`**: when an alert's problem is over, the server publishes `alert_resolved` and the bot deletes that alert's message.
  The Admin page lists the alerts that last.
- **`#notification`**: the line posted when a run starts, with the link of its thread, is deleted once the thread is gone
  (retention, a deleted conversation). Reminders, summaries, mail and update news stay.
- The bot deletes only its own messages, in its own process. It needs *Read Message History* in the three channels (the Admin
  page's Discord tab shows it when it is missing).

**Smaller changes:**

- **An automation run's first message in Discord:** the instructions and the data of a run (a mail, a pull request) fill several
  messages. The thread now shows only where the run came from: a hook's events, one line each (five at most, then `+N more`),
  or a schedule's name and the moment it was due. Clara is still given the whole message; the web site shows it whole.
- **GitHub is a pack:** the five `github_*` tools are offered only when the **GitHub** pack is switched on in the « + » menu (off in
  a new conversation), and only with a token and a repository set. A hook's run gets it from the tools its list names. What already
  used GitHub keeps it (see *What changes when you update*).
- **Run lines:** the Moodle and Auriga tools and `present` have their own words in the lines that say what Clara did, on the web
  site and on Discord.

**What changes when you update:**

- **Discord, once:** the first time the updated bot starts, it deletes **all its older messages in `#alerts`** (they carry no key,
  so nothing says which problem they were about; an alert that still lasts is on the Admin page and is posted again at its next
  repeat), and it reads the whole of `#notification` and `#approval` to delete the stale lines and cards. Give the bot *Read Message
  History* in those channels first, or it cleans nothing.
- The GitHub tools disappear from a conversation or a schedule that never used them, until you switch the pack on. A conversation
  and a schedule that called a GitHub tool before are given the pack once.
- The Moodle/Auriga pack is off everywhere and does nothing until a site is connected.
- A note Clara writes no longer shows a card in the chat; she hands files over with `present`.

**Interface changes:**

- **New routes:** `POST /v1/connections/moodle/start`, `PUT /v1/connections/moodle`, `DELETE /v1/connections/moodle`,
  `POST /v1/connections/auriga/start`, `POST /v1/connections/auriga/finish` and `DELETE /v1/connections/auriga`.
  `GET /v1/connections` also lists Moodle and Auriga. The messages of a conversation carry `presented`.
- **Tools:** 89 (83 before). New: `present`, `school_calendar`, `school_grades`, `moodle_courses`, `moodle_files`,
  `moodle_file_save`. The five `github_*` tools are in the pack GitHub.
- **Events:** the stream event `present` (a card for a presented file); the event `alert_resolved`, for the Discord bot only.
- **Commands:** `/school [status] | disconnect <moodle|auriga>`; `clara moodle connect` and `clara auriga connect`.
- **Secrets:** `moodle_token` and `auriga_refresh_token`, set by the sign-in, never by hand. **Alerts:** `moodle` and `auriga`.
- **Auto levels:** the classes `school_read` (asks from level 2, runs from 2) and `school_save` (asks from 2, runs from 3). Targets
  `school:moodle` and `school:auriga`.
- No new `CLARA_*` setting and no new runtime setting.

**Migrations:** 0028 adds the shorter text Discord shows for a question (`messages.shown`), 0029 gives the GitHub pack to what
already used GitHub, and 0030 adds the Moodle and Auriga connections (it rebuilds `connections` and `resources`, and keeps every
repository and Drive file you added). The server takes its backup before running them.

**Docs:** [DECISIONS.md](docs/DECISIONS.md) (« Clean Discord channels », « GitHub is a pack », « Moodle and Auriga »,
« Presenting a file », and the first message of an automation run), [FEATURES.md](FEATURES.md) and
[OPERATIONS.md](docs/OPERATIONS.md) (« Moodle and Auriga (EPITA) »).

## v1.4.0 — 01/11/2026

**A firewall against text written to steer Clara, and tool calls booked for later.** A web page, a mail or an attachment can
carry sentences meant for an AI. Until now Clara read them as they were and the gate was the only backstop. Now a separate
model reads that text first, and a conversation that read something from outside asks before it lets private text leave.
Clara can also book a tool call to run later (« trash this mail in two days »). **The reader is on after the update** (see
*What changes when you update*).

**The quarantined reader.**

- **What it reads:** the text of a web page, of a mail, of an attachment, of a workspace file that came from outside, and the
  results of a web search or a mail search. It is a separate model call with **no tools and no memory**, and it must answer with
  one JSON object of a fixed shape, which is checked field by field. Only that checked report reaches the conversation: a summary
  and an answer to the model's `focus` (what to look for), up to 10 facts and, for a mail, the kind of message, what the sender
  asks for and the dates it names. Text addressed to an AI sets `addressed_to_ai` and the report carries a warning.
- **What the conversation no longer sees as written:** the sender's name, a mail's subject and preview, a page's title and the
  words of its links, and an attachment's name. The headers it gets are addresses, dates and ids. In a list (a search, a mail
  search) a result is its address and a one-line gist of 160 characters.
- **It fails closed:** if the reader cannot answer (no model, an error, two answers that are not usable), the page, mail,
  attachment or file is **not** given to the conversation and the tool says so; a list is shown without its gists.
- **What it costs:** one model call for a page, a mail or an attachment, one for a list, in the usage log under the kind `reader`.
  The model is `reader_model`, else the one of titles and summaries; it is local when the conversation is local only. The
  conversation stays tainted afterwards.
- **Hooks:** a run that a mail started is told the sender's address, the ids, the flags and a gist, not what the sender wrote.
  GitHub events are shown as they were. Notifications (for you, not a model) and the *Test* dry run are not changed.

**Asking more after outside content.**

- **Fetching an address nobody gave** (`fetch_other`) asks in a tainted turn, whatever the level and the rules say. This
  **reverses** the choice of 30/10 that left it out: an untrusted host can carry private text in its path. An address you wrote
  or a search returned is still read without asking.
- **A search query that repeats private text** asks: in a tainted turn, a query that repeats four words in a row, or an
  identifier (an email address, a reference with a digit), from a mail, a file, a note or a fact, that you did not write. A query
  that looks like a secret asks too. It is a screen, not a guarantee (`THREAT-MODEL.md` says what passes).
- **Where a workspace file comes from:** a file that arrived from outside (an attachment kept by `mail_attachment_save`, what a
  script changed when it ran with the network) is marked `quarantine`, and one Clara wrote after the conversation read outside
  content is marked `tainted`. Reading a marked file taints the conversation, even a new one. The marks follow a move and
  survive a delete and its undo. You trust a file on the Library page (**Trust this file**), with `/trust <path>` or through the
  API; a file whose content changes is untrusted again. Only a token that may answer every request can trust, and the model
  has no tool for it.
- **Not covered yet:** GitHub, Drive and folder files keep the taint flag only, and a script that prints a marked file gives its
  text to the conversation (see [TODO.md](TODO.md) and [THREAT-MODEL.md](docs/THREAT-MODEL.md)).

**Booked calls.**

- **How it works:** with the **Booked calls** pack of a chat (off until you switch it on, never offered to a run), Clara calls
  `deferred_book` with a tool, its arguments and a date (between a minute and 366 days ahead, 50 waiting at most). The request
  shows the whole call and its date and you allow that exact call once, as a request to make an automation does. At the due time
  the server runs it by itself with the saved arguments: no model turn, nobody in the conversation.
- **What still stops it:** the floor, the local-only rule and a rule that **refuses**; `deferred_book` refuses at once a call that
  a rule would refuse then. A rule that **asks** turns the call into an ordinary approval request that runs only if you allow it
  within 24 hours. A call whose summary changed since you read it (a mail already trashed, an automation edited) is not run.
- **When it ran:** you get a notification (category `booked_calls`) saying it was done, failed or not run; Clara is not told. A
  call due while the server was off runs once when it comes back (the `late:` alert says so); a call that was running when the
  server stopped is marked `failed` and never run twice. A local-only call's notice stays off Discord and scripts.
- **Where to see them:** the **Booked calls** tab of the Tasks & reminders page, with **Cancel** for one that waits; Clara can
  list and cancel them too. Finished calls are kept 30 days.

**Smaller changes:**

- **Request cards name the item:** a request about a mail or a Drive file shows the subject and sender of the mail (the name of
  the file) in quotes, with the id last, on the web site, the island and the phone. Clara's own prompt gets the plain wording.
- **A local-only conversation's request never reaches Discord:** not its `#approval` message and, for the Discord token, not
  `GET /v1/approvals`. The other clients still get it.
- **The web site copes better with a slow link:** a conversation and its messages are fetched together; a GET is tried again twice
  after a network error, a timeout or a 502 to 504 (a write never is); the time limit counts only the wait for an answer to start;
  a conversation that failed to load takes no action (no Send, no menu). A long conversation is drawn newest first, a few
  exchanges at a time, and only the messages near the screen are in the page, so a conversation of thousands of messages no
  longer freezes the tab. The browser's find and a text selection across windows do not see the messages that are out of the window.
- **`GET /v1/admin/status`** (polled every few seconds by the phone and the island) no longer reads the disk and git on the
  event loop: one look at a time, and a poll during a slow one gets the last answer.

**What changes when you update:**

- The reader is on. Pages, mails and attachments cost a model call and Clara no longer sees a mail's subject or a sender's name
  as written. `reader` off (Admin page) brings the old behaviour back for the text; the new asks stay.
- A conversation that read outside content now asks before fetching an address nobody gave.
- The Booked calls pack is off in every conversation until you switch it on.
- The Discord category `booked_calls` goes to `#notification` unless you route it elsewhere.

**Interface changes:**

- **New routes:** `GET /v1/deferred` and `DELETE /v1/deferred/{deferred_id}`; `GET /v1/workspace/provenance`,
  `POST /v1/workspace/trust` and `DELETE /v1/workspace/trust`.
- **Changed:** `GET /v1/approvals` leaves out a local-only request for the Discord token.
- **Tools:** 83 (80 before). New: `deferred_book`, `deferred_list`, `deferred_cancel`. `web_fetch`, `mail_read`,
  `mail_attachment_read` and `ws_read` take `focus`; what `web_search`, `mail_search` and `ws_search` show is changed as above.
- **Command:** `/trust [list] | <path> | untrust <path>`.
- **Settings:** the runtime settings `reader` (on), `reader_model` (empty) and `reader_max_chars` (40,000). No new `CLARA_*`
  setting. The auto-level class `deferred` asks from level 2 and runs at the last.

**Migrations:** 0025 adds the booked calls (and the time zone of a request), 0026 remembers whether the turn that booked a call
had read outside content, 0027 adds the marks of the workspace files and the conversations kept tainted. The server takes its
backup before running them.

**Docs:** [DECISIONS.md](docs/DECISIONS.md) (« Deferred tool calls », « A firewall against tainted conversations »),
[FEATURES.md](FEATURES.md), [THREAT-MODEL.md](docs/THREAT-MODEL.md) and [DATA-MAP.md](docs/DATA-MAP.md).

## v1.3.0 — 31/10/2026

**Cleaning up what automations make.** Every hook run and every run of a per-run schedule leaves a conversation behind, and
they pile up. You can now set limits and Clara deletes the conversations of her automations that pass them. **Nothing changes
until you set one:** all the limits are off (0) after the update, and no conversation is deleted.

- **What is cleaned:** the conversation of each hook run and each conversation a per-run schedule makes. Never touched: a
  schedule's shared conversation, the chats reminders and tasks post into, project chats and every other conversation. Messages
  you talk in are still kept until you delete them.
- **Two limits, whichever comes first:** an **age** (days and hours since the last message) and a **count** (the latest N
  conversations of each schedule or hook). A kept conversation takes its place in the count.
- **Where you set them:** three new runtime settings on the Admin page (`automation_keep_days` with `automation_keep_hours`,
  and `automation_keep_last`), and a **Cleaning up** section on each schedule (per-run) and hook of the Automation page, with
  its own limits. Empty follows the Admin setting; `0` there means no limit for that automation.
- **Kept whatever the limits:** a pinned conversation; one **you** archived (an archive made by Discord's idle week or by
  switching a history group off does not count, and neither does closing a run's thread by hand on Discord: archive it from
  Clara to keep it); a run that is queued, running or waiting for an answer; a conversation with an approval request pending.
- **Said before it is kept:** deletion is for good, so the Admin page asks to confirm a limit that would delete something, the
  Automation form writes how many conversations the next pass would delete, and Clara's request says it too. The counts only
  include what the change adds to what the limits already saved delete.
- **Clara's Automations tool** may change the limits, as an ordinary change that asks (`-1` follows the setting). If more would
  be deleted by the time you allow it than the request said, nothing is changed and Clara asks again. The global settings are
  not in the tool.
- **How it deletes:** a pass every 10 minutes, in a loop of its own. It is the usual deletion: messages and files go, the
  Discord thread is removed, the run keeps its row without the link, and the facts the automation learned stay. Backups keep
  the text for as long as for any deleted conversation.

**Interface changes:**

- **New route:** `GET /v1/retention/preview`: how many conversations the next pass would delete for limits not saved yet
  (the runtime settings as given, or with `kind` and `id` one automation's own). Nothing is deleted.
- **Changed:** `POST /v1/schedules`, `PATCH /v1/schedules/{schedule_id}`, `POST /v1/triggers` and
  `PATCH /v1/triggers/{trigger_id}` take `keep_days`, `keep_hours` and `keep_last` (null follows the settings).
- **Tools:** `automation_create` and `automation_update` take `keep_days`, `keep_hours` and `keep_last`.
- **Settings:** the runtime settings `automation_keep_days` (0), `automation_keep_hours` (0) and `automation_keep_last` (0).

**Migrations:** 0024 adds `keep_days`, `keep_hours` and `keep_last` to schedules and hooks, empty on the ones that exist
(they follow the settings). The server takes its backup before running it.

**Docs:** [DECISIONS.md](docs/DECISIONS.md) (« Automation retention », with the decisions of this release),
[FEATURES.md](FEATURES.md) and [DATA-MAP.md](docs/DATA-MAP.md).

## v1.2.0 — 30/10/2026

**A memory for each project, schedule and hook.** Next to the global memory, every project, schedule and hook keeps a memory
of its own, shared by all its conversations and runs: what Clara learns in one, the next one knows. A standing rule such as
« remove the newsletters of Acme » reaches every run that needs it. Clara chooses where each fact goes (`remember` takes a
`scope`) whenever the conversation has a project or an automation; nothing is chosen for her otherwise. The Memory page keeps
the global memory; the others are on their own pages: the **Memory** panel of a project, and the **Memory** button of a
schedule or a hook.

- **Which memories a conversation reads:** the global one, its project's and its automation's. `recall_facts` searches them,
  and `forget` reaches only them.
- **Waiting facts:** after outside content (a web page, a mail, a Drive file, an issue), what Clara saves for a project or an
  automation is stored unconfirmed and hidden from every conversation until you confirm it on that page. A run nobody watches
  that leaves one sends one notification, without the fact's words.
- **Limits:** 100 live facts per project, schedule or hook, of which 20 may wait for your confirmation. The prompt shows each
  memory within `CLARA_SCOPE_FACTS_TOKEN_BUDGET` (1,000 tokens), pinned facts first.
- **Deletion:** deleting a project, a schedule or a hook deletes its memory with it, every fact included (expired and replaced
  ones too). The delete dialogs and the Discord request say how many.
- **Private conversations:** an incognito conversation reads and writes none of it. A local-only one reads its project's and
  its automation's memories but never writes to them.

**Changes you will notice:**

- **A conversation that has read untrusted content stays tainted for the rest of it.** In 1.1.0 the taint lasted while the
  content was still in the prompt. Now every later turn is tainted too, so an outside write (sending mail, a GitHub or Drive
  change, a networked script, a change to an automation) asks in those turns as well, even when the page was read long before.
  The last level of a chat still suspends this rule, as before.
- **Only Confirm confirms a fact.** In 1.1.0 editing a fact confirmed it, pinning included. Now pinning, dating, categorising or
  editing a fact that waits leaves it waiting until you press Confirm.
- **A fact that waits cannot be replaced.** Confirm it, or delete it, first.

**Interface changes:**

- **New route:** `GET /v1/memory/scopes`: for each project, schedule and hook that has a memory, its live facts (`facts`), how
  many wait for you (`waiting`) and every fact it keeps (`total`).
- **Changed:** `GET` and `POST /v1/memory/facts` take `scope`: empty for the global memory, else `project:<id>`,
  `schedule:<id>` or `hook:<id>`.
- **Tools:** `remember` takes `scope` (`global`, `project` or `automation`); `recall_facts` and `forget` reach the conversation's
  memories as well as the global one.
- **Setting:** `CLARA_SCOPE_FACTS_TOKEN_BUDGET` (1000).

**Migrations:** 0023 adds a scope to every fact (the facts that exist stay in the global memory), gives the tombstones a scope,
and deletes a memory together with its project, schedule or hook. The server takes its backup before running it.

**Docs:** [DECISIONS.md](docs/DECISIONS.md) (« A memory for each project, schedule and hook », with the decisions of this
release) and [FEATURES.md](FEATURES.md).

## v1.1.0 — 30/10/2026

**Auto levels.** What happens to a call when no rule matches is no longer a fixed table of chat and unattended defaults:
each conversation runs at a **level**, and the level decides, tool by tool, what is refused, asked or run. **Read the
"Changes you will notice" list below before updating**: several things that asked in a chat, or ran in a schedule, now sit at
a level of their own.

- **The ladder:** level 0 refuses every tool, the last level runs every tool, and four stand between at first (1 Trusted
  read, 2 Any read, 3 Files and vault, 4 Mail; the last is Everything). You can add, rename and remove the levels between the
  first and the last (at most 10 in all). A new level acts like the one below it until you edit it, and removing one never
  makes anything more permissive: what was set to it moves down (a conversation, a default) or up (a tool's threshold).
- **Tool thresholds:** each tool has the level it **asks** from and the level it **runs** from; below the first it is refused.
  A tool follows the default of its action class (the table in FEATURES.md, « Auto levels ») until you change it. They are
  kept class by class: a script with network (`run_network`) and one without (`run`), an address you wrote (`fetch_trusted`)
  and any other (`fetch_other`), a normal and a hidden file of your computer's folder each have their own default, and a
  change to one leaves the others as they were. A setting without a class covers all the classes of a tool.
- **Where a conversation's level comes from:** its own level, else the schedule or hook it belongs to, else its project, else the
  server default (new runtime settings `auto_level_default` for a chat and `auto_level_unattended` for a schedule, reminder or
  hook run, both 3 at first, on the Admin page). A conversation with none of its own *follows*, so changing a project's level
  changes all its conversations that follow it. The level is read again at every tool call: lowering it stops the next tool
  of a turn that is running.
- **Where you set it:** a **level selector** in the chat (a new conversation can be started at a level; choosing the last level
  asks first), the **Auto level** of a project, of a schedule and of a hook, the **Auto mode** page in Settings (the ladder, the two
  defaults, and every tool's thresholds with a bar showing refuse, ask and run at each level, changed one tool or one action
  class at a time), `/level` in the console (`/level tool <name> [<class>] [<ask> <run> | reset]` and the rest), `/level` in
  `clara-chat` and in Discord (inside a conversation), and the API.
- **A refusal of the level is final:** no rule can open a tool the level refuses, so level 0 really means no tool. Where the
  level asks or runs, your rules still decide first (an `ask` rule asks, a `refuse` rule refuses). A request you already
  answered runs as it was shown, whatever the level became meanwhile.
- **The last level of a chat suspends the tainted-turn rule and the secret check** (your choice; the selector and the Auto mode
  page say so). Levels 1 to 4 keep both, and a run nobody watches never has them suspended. The folder of your computer
  (`folder_read`, `folder_sensitive`) is refused to a run nobody watches at every level.
- **Who may change a level:** a level lets calls run without a card, so it is an answer given in advance. A token that may
  answer every request (web, terminal, console) may change anything; the Discord bot may lower a conversation's level or keep it,
  never raise it, and cannot change the ladder, the defaults, the thresholds or the level of a project, a schedule or a hook;
  a script token may change nothing. The model has no tool for it, and the Automations tool has no level field.
- **The turn after an approval** keeps the level of its conversation: in a chat, the default of a chat, not the default of
  runs nobody watches. It still waits for no answer, and the raises still hold.
- **Audit log:** each call a level lets through is a `ran` line whose detail names the level (« level 3 (Files and vault) »), and
  each change of a level, a default or a tool's thresholds is a line with the outcome `level`.
- **Approve all next** is unchanged: it still answers an `ask` for a while, and a level that asks is an `ask` it can answer.

**Changes you will notice** (the new defaults follow the ladder, not the old table; change a tool or a whole class on the
Auto mode page to get the old behaviour back):

- Any URL is fetched without asking from level 2 (it asked in a chat and was refused unattended). A turn that read untrusted
  content can therefore put text in an address it fetches; only content that looks like a secret is raised.
- Overwriting and deleting workspace files and vault notes run without asking at level 3 (they asked).
- Mail drafts, labels, marking read and the Trash run from level 4 and ask at level 3; the first three ran in a chat before. A hook
  that drafts mail is held until it has level 4.
- Sending mail, GitHub and Drive changes, scripts with network, automations and the Discord tools are refused below level 4,
  ask at level 4 and run at level 5. With both defaults at 3, **a chat that sent mail or opened a pull request after a card now
  needs level 4 first.**
- Every schedule, reminder and hook runs at `auto_level_unattended` (3) until you give it, or its project, a level.

**Interface changes:**

- **New routes:** `GET` and `POST /v1/levels`, `PATCH` and `DELETE /v1/levels/{position}`, `PUT /v1/levels/defaults`,
  `PUT` and `DELETE /v1/levels/tools/{tool}` (with `class`), `GET` and `PUT /v1/conversations/{id}/level`, and `PUT`
  `/v1/projects/{id}/level`, `/v1/schedules/{id}/level`, `/v1/triggers/{id}/level`. `POST /v1/chat` and
  `POST /v1/conversations` take `auto_level`.
- **Changed:** the `defaults` of `GET /v1/rules` list each class with `ask_from` and `approve_from` (they had `interactive`
  and `unattended`) and the response carries the ladder; the rule tester (`POST /v1/rules/test`) takes a `level`.
- **Migrations:** 0021 (the ladder in `auto_levels`, the thresholds in `tool_levels`, an `auto_level` column on conversations,
  projects, schedules and hooks) and 0022 (thresholds kept per action class). The server takes its backup before running them.

**Docs:** [TODO.md](TODO.md) (planned work), a new [code review](CODE_REVIEW.md) and an [audit](docs/audits/audit-2026-10-21.md)
of `src/`, the decisions of the levels in [DECISIONS.md](docs/DECISIONS.md), and the threat model and the data map brought up to date.

## v1.0.0 — 28/10/2026

First release of the rewrite: Clara for one person on one machine, built from zero following
[the rebuild plan](clara-rebuild-plan.md) and [the review](docs/REVIEW-RESPONSE.md). Nothing is migrated from the
earlier server: the new Clara starts empty.

- **Access:** Tailscale only (`tailscale serve`, Funnel refused at start and turned off if it appears), a hashed,
  revocable token per client, a failure limiter, web cookie plus `X-Clara-Web` header, `/docs` only in debug.
- **Secrets:** an AES-GCM store in the database; its key in a systemd credential, never in the data folder; scrypt
  (N=2^17, salted) for passphrases; `clara secrets rotate`.
- **Models:** local Ollama hosts, Ollama cloud, Gemini, DeepSeek, Mistral and OpenCode Go (its own models, the `-free` ones it lists included; OpenCode Zen's free models are not offered, as OpenCode keeps them for its own app).
  OpenCode's models of APIs Clara does not speak are told apart from the rest (a table made from models.dev), kept out of
  the pickers and behind a selector on the Models page, with the reason; so are the pictures it cannot give to a text-only
  model. A 403 that is not about the key (OpenCode's free tier) is no longer reported as a refused key.
- **Chat:** streaming, versions (edit, ask again), titles, compaction that never cuts silently, a time budget per
  answer, separate model slots for background work, fallbacks that never leave a local choice, incognito and
  local-only conversations, attachments (PDF, Word, text, pictures, animations), client-side tools. An answer goes on
  when the web page is closed or left (`keep_running`), can be followed again from its start and stopped on purpose;
  one that uses all its tool rounds says so. Web search goes to the Brave Search API when a key is set (Admin,
  Secrets), with SearXNG as the fallback, and says why when no search service can answer. A long conversation is summarised after its answer is complete, shown as
  "Compacting the conversation…" (the stop button then reads "Stop compacting").
- **Memory:** facts with source, confirmation, supersede, expiry and forget tombstones; FTS5 search; history search.
- **Time:** reminders, tasks with sub-tasks, unattended schedules, notifications, an event store with a cursor per
  client; zone names only, so daylight-saving changes do not shift anything.
- **Knowledge:** projects (files, `.zip` archives, GitHub snapshots), conversation files, a slim Obsidian vault (seven
  tools behind `open_second_brain`), forms.
- **Rule gate:** allow, ask or refuse for every tool call; editable rules; the tainted-turn rule; secrets leaving the
  machine raise to ask; approvals from any client (Discord buttons included, destructive excepted); an audit log.
- **Approve all next:** a button on a chat's approval card (web site) that allows the request and the next ones of the same
  tool in that conversation without a card, while the page stays open: workspace and vault changes only, never after untrusted
  content or for content that looks like a secret, ended by Stop, a silent page (90 s), 30 minutes or 50 calls (new runtime
  settings `approve_all_minutes` and `approve_all_calls`, on the Admin page). A banner at the foot of the chat shows what is on;
  every call stays printed and is in the audit log.
- **Workspace:** a git repository with a commit per change and undo; scripts in rootless Podman with no network, an
  empty environment and resource limits.
- **Connectors:** SearXNG search, SSRF-safe page fetching, GitHub with a fine-grained token and a repository list,
  Google Drive with `drive.file` and the Picker.
- **Clients:** a Svelte web site in the first site's design (the Prussian-blue rail, Clara's portrait, Hanken
  Grotesk and Epilogue, with darker muted text for reading; the conversation list in the rail; Settings pages grouped under one tab bar; drawn checkboxes), `clara-chat`, `clara-admin`, a Discord bot for your own private server (chat in `#general`, approvals with buttons in `#approval`, reminders and other news in `#notification`, alerts in `#alerts`; no direct messages; it can start with the server: `CLARA_DISCORD_AUTOSTART`), the HTTP API.
- **Web site design system:** every colour written once as `light-dark()` (no duplicated dark theme), one type scale,
  a 2px space grid, shape, motion and stacking tokens, and a "negative" surface shared by the rail and the Admin console
  ([docs/WEB-DESIGN.md](docs/WEB-DESIGN.md)). Questions (delete, revoke, a secret's value) are a dialog in the site's
  own style instead of the browser's `confirm()` and `prompt()`, so a secret is typed in a masked field. Every control
  has an accessible name; views are a segmented control with `aria-pressed`; a skip link and a `<main>` landmark;
  drawers move focus and make the page behind inert; toasts wait while pointed at and can be dismissed; touch targets
  of 36 px and up; a high-contrast fallback. Fixes: the rail overflowed by 7 px and pushed Sign out out of view, the
  Settings alert count was dark red on blue in the light theme, and the Admin console's input border was too faint.
- **Web site, second pass (a design review):**
  - **Layout:** a page's title, its Settings tabs and its body start at one left edge at any width (`--col-pad`, drawn
    from the width of `.content`), and every Settings page has the same width (Connections was narrower, so the page
    jumped between tabs). On a phone the open Settings tab scrolls into view (Models, Usage and Admin were off-screen).
  - **Tasks and Schedules:** the list comes first; the form opens from **New task** / **New automation** (and from **+ Sub**
    and **Edit**), with its fields labelled above them, focus in the first field and back on the button afterwards. The
    Tasks row no longer collapses on a phone (the title was 0 px wide, under the buttons), and its actions are quiet at
    rest with text at full strength (the faded buttons were 3:1, under the 4.5:1 the design asks for). Tools a server
    cannot give (no vault, no Discord bot) are disabled on Schedules, as in the chat's menu, not marked red. Next runs
    are dated like everything else, not ISO text.
  - **Phone:** a conversation's pin, rename and delete are one ⋯ button that opens them, named, under the row (the three
    icons took 40% of the title); tables are as wide as their words and scroll sideways instead of breaking them in
    the middle; the touch size of the page links is 44 px.
  - **Copy and state:** settings the server names (`CLARA_VAULT_PATH`…) are set in code style after a plain sentence;
    "off (off (CLARA_RUN=off))" is now "off: CLARA_RUN is set to off" (the server's message is `CLARA_RUN is set to
    off`). Admin Status is a list of facts with `ok`/`warn` tags; allow, ask and refuse are `ok`, `warn` and `danger`
    tags in the rules. A new conversation says what Incognito and Local only mean once ticked (a tooltip does not exist
    on touch); the rail no longer repeats "web ·" on every conversation.
  - **A message with documents:** reopened from the history, it drew the whole attached document inside the purple bubble
    (a 40,000-character document made a bubble many screens tall); the bubble now holds only what you wrote, with a chip
    per file (its size in the tooltip), as while you were sending it. Edit changes your words and sends the files again
    with them; Ask again is unchanged. The stored message is not touched: Clara still reads the documents in it.
  - **Keyboard:** the Upload and Add files buttons are reachable by Tab (their file input was `hidden`, which cannot take
    focus); empty table headers say "Actions" to a screen reader; a table that scrolls sideways has a focus stop.
- **Live log:** an Admin **Logs** tab streams the server's log and the traffic records as they happen (source and
  level filters applied on the server, pause, follow, clear). Memory only: the last 500 lines, secrets masked, no
  sign-in addresses, never the debug content. New route: `GET /v1/admin/logs/stream`.
- **Tool packs:** special tools a conversation or a schedule is granted, listed by `GET /v1/packs`: web search, second
  brain, **day conversations** (`day_conversations`, `read_conversation`), **day activity**, **files created**
  (`files_created` lists a day's files in short lines, `read_created_file` reads one on demand, whole or as the day's
  diff), **daily notes** (a range), **automations** (chats only: `automation_list`, `automation_create`,
  `automation_update`, `automation_delete` read, make, change, pause and delete schedules and hooks; the new action class
  `automation` asks in a chat, is refused unattended and asks again after untrusted content; the request shows the whole
  automation), and, for scheduled runs, **ask you** (`ask_person`, `finish_run`) and **Discord thread**.
  In the web chat the attach button became a **"+" menu**: add files, switch the packs, web search and the second brain on
  or off, choose the project; the choice is saved with the conversation, and `/tools` does the same on Discord and in the
  terminal. A pack decides which tools exist, never what the gate allows. Incognito conversations are never read back;
  local-only ones only from a local-only conversation.
- **Schedules grew up:** packs, a model of its own, one conversation per run, a run that **asks and waits** for your answer
  (`waiting`, reminded once, closed from what Clara has, `finish_run`), what to do with runs missed while the server was off
  (`skip`, `latest`, `all`) and with a run that comes due before the last is over (`skip`, `replace`, `queue`). The
  Automation page has all of it. Fixed: "Run now" on the Automation page failed (the route needed the server's event loop).
- **Try again:** a reply on the web site that failed or was cut off has a **Try again** button (its question is asked again; a new version when it is stored). Schedules have `attempts` (1 to 3, 3 by default): a run the model could not answer is tried again after 1 and 5 minutes, unless it had already used a tool or written text. The Automation page has the setting; the API takes `attempts` on create and change.
- **The daily note is a schedule:** "Bilan du jour" is made once at start when there is a vault (every day at 23:59). It
  reads the day with the packs' tools, asks you one question on the web site and Discord (a thread under it in `#general`),
  waits for your answer, writes the day into a block of that day's daily note (`vault_daily_block`, `[[links]]` kept only
  for notes that exist), marks the tasks you confirmed, and the thread is deleted when it ends. It replaces the built-in
  recap of the same day (`CLARA_RECAP*`, `/recap`, `write_daily_recap`, the `recap` alert and the `checkin` event are gone;
  an earlier recap's days become its runs). The vault's daily note now follows the Clara vault's own layout
  (`types.daily.folder` with `daily_format`, such as `1-daily/2026/2026-10-18.md`), is made from `_templates/daily.md`,
  and `vault_daily` adds its lines under `## Log`. New: `ask` event, `discord` action class, `CLARA_DAY_DIGEST_CHARS`,
  `CLARA_WAITING_REMIND_AT`. The Discord bot needs *Create Public Threads*, *Send Messages in Threads* and *Manage Threads*
  in `#general`.
- **Conversation history of the web site:** the rail groups the conversations of each project and each schedule under
  its name (the latest 5, then "Show more"), above the loose ones; the **Chat** link is gone (the logo and **New chat**
  lead to the same page). Each project and schedule has a **Show in history** button, off at first: a conversation is
  listed only when its schedule (else its project) is on, a search finds them all, a pinned one always stays. New:
  `in_history` on `PATCH /v1/projects/{id}` and `PATCH /v1/schedules/{id}`; `kind=any`, `history` and `group` on
  `GET /v1/conversations`.
- **Discord conversations can be hidden in the rail:** a switch in the account menu, kept in the browser, on at first.
  A pinned conversation and a search still show them. New: `hide` on `GET /v1/conversations`.
- **Operations:** tagged releases with checksums, optional Ed25519 signatures, preflight on a database copy and
  automatic rollback; nightly SQLite backups and restic copies; alerts; metadata-only traffic log (a failed model call keeps
  its HTTP status and the provider's error code, never its text); `clara doctor`.
- **Mail (Gmail):** one more connection on the Connections page. Gmail through its API with `gmail.readonly` and
  `gmail.compose` (and `gmail.modify`, see below; a token of its own, not Drive's). Six
  tools (`mail_search`, `mail_read`, `mail_attachment_read`, `mail_attachment_save`, `mail_draft`, `mail_send`) and three
  gate classes: reading and drafts are allowed, sending asks in a chat (the whole text and every address in the request,
  shown in full), is refused unattended, cannot be approved from Discord, and is raised to ask after untrusted content
  whatever the rules say. Rules can name a recipient (`mail:to:*@example.com`). What a message says is cleaned of hidden
  characters and CSS-hidden text and handed over as data; the sign-in proves the token reaches a mailbox before anything is
  kept; optional new-mail notifications (sender and subject only; a backlog from a stop is taken oldest first, none skipped). The tools, the classes and the limits are in FEATURES.md (sections 8, 9 and 10), the reasons in DECISIONS.md, the setup in OPERATIONS.md. Email
  connectors move out of NON-GOALS.md.
- **Mail labels, the read mark and the Trash:** Clara lists your Gmail labels, makes one, adds or removes your labels on a
  message, deletes one of your labels (its messages stay), marks a message read, and moves a message to the Trash
  (`mail_labels`, `mail_label_create`, `mail_label`, `mail_label_delete`, `mail_mark_read`, `mail_trash`). Never archived,
  never emptied, never a permanent delete. The Gmail token gains `gmail.modify`: **every Gmail connection
  made before this asks you to connect Gmail once more.** The mail tools are a **Mail pack** that the "+" menu switches on
  (off by default); migration 0016 adds it to schedules whose runs called a mail tool, and a hook gets it from its tools.
  A label is allowed in a chat; a trash asks, and "Approve all next" covers it even after mail was read (the owner's
  choice); unattended, both wait for you.
- **Hooks:** Clara acts when something happens outside. A *trigger* you write (`/triggers`, `POST /v1/triggers`; the model cannot
  make one) matches new mail by field (no regular expression), and either notifies you or runs Clara: unattended, **tainted from
  its first word**, with **only the tools you list** (by default: read mail and notify), in a conversation of its own, listed under the
  hook in the web history (a group like a schedule's, off until you switch it on). Events are stored once; the events, the runs they plan and the mail poll's place are one transaction, so a stop
  loses nothing and repeats nothing. Mail that arrived while Clara was off is handled by the trigger's `catch_up` (`all` by default,
  at `max_per_hour`; `latest`, `digest`, `skip`), a run the stop cut is not repeated unless asked. Also fixed: mail past the 50th
  that arrived during a stop was never announced; the poll now takes a backlog oldest first and forgets its place when nobody
  listens. Schema version 9 adds `trigger_events`, `triggers` and `trigger_runs`; version 10 gives a hook its `in_history` switch and removes the project that was made for each hook when it held nothing else. The web site lists hooks on the Automation page, with schedules (list, form with a condition builder, test, runs, events seen); GitHub pull requests and pushes came next (see « Hooks on GitHub » below).
- **Discord page:** the Admin page has a **Discord** tab: whether the bot is connected and what it sees in each of its four
  channels (their names, the rights it lacks), a **test message** per channel, and which channel carries each of twelve kinds of
  message (`#notification`, `#general`, `#alerts` or off on Discord; hook results and failures, new mail, Clara's own notices and
  the rest can now be told apart). Approval requests stay in `#approval`, the questions of scheduled runs in `#general`, and alerts
  cannot be switched off. The server tells the bot each event's channel, so the choice applies to the next message; with nothing
  chosen every message goes where it always went. The bot's heartbeat now also carries its name, its channels and the result of a test.
- **Questions and quizzes:** `qcm` is split in two. `ask_questions` (new) asks you up to four questions with choices while Clara works: they replace the box you write in, one after the other (a last "Other" line to write anything, a review step, Escape to dismiss), and the turn waits for your answers. `qcm` still makes a quiz, now opened in a **side panel** on the right of the conversation, one question at a time as in NotebookLM (progress bar and arrows, hint, check, skip, explanation, final score, retry): each answered question is corrected by Clara at once, a skipped one does not wake her, and the progress is kept on the server. The same panel lists, as cards you can download, the workspace files Clara wrote in the conversation. Migration 17 adds `quiz_attempts` and `quiz_answers`; new routes `GET /v1/conversations/{id}/panel`, `POST …/qcm/{ref}/answer|skip|retry` and `POST …/questions/{ask_id}`. A QCM made before this keeps its answers (one message) and shows in the panel.
- **Project tools and the QCM pack:** a project is made in steps like an automation (Basics, Content, Tools, Review), with a card for each way to start and for each special tool, and it says which special tools its new conversations start with (Mail in every one, say): `packs` on `POST` and `PATCH /v1/projects`, copied to each new conversation of the project, from any client; the project's page has a **Special tools** panel. `qcm` is now a special tool, the **QCM** pack, off until you switch it on (in the "+" menu or as a project's default); conversations made before do not get it. `ask_questions` stays always offered. Migration 18 adds `projects.packs`.
- **Side panel: vault notes and links to the Library:** the panel also lists the vault notes Clara created or edited in the conversation, and a click on a file or a note opens it in the Library (`#/library?path=…`, `#/library?view=vault&note=…`; a file keeps its download button). Each commit Clara makes in the vault in a conversation now ends with the line `Conversation: <id>`, as the workspace's do; notes written before it are not listed. `GET /v1/conversations/{id}/panel` returns `notes` beside `files`.
- **Automation forms:** the schedule and hook forms on the web site are told in steps (Trigger, Action, Tools, Runs, Review) with a bar at the foot that stays in view, a choice of radios in place of the short dropdowns (the hook's trigger as cards), a condition builder that reads as a rule, a last step that says the whole in words, and a form that does not let you go on while a step has something missing or invalid (a name, a prompt, a time, a number): Next says what, shows the error and puts the focus on the field. Nothing changes in the API or in what is stored.
- **Conversations in Discord:** the conversations of each project, schedule and hook shown in the history, and the others, are threads in a forum per place in your Discord server (a category each), with the answer written as it comes, Discord's messages read by Clara with the same tools, and archive and deletion followed both ways (a deletion on Discord asks for your approval first). Local-only conversations stay on the web site. The bot needs Manage Channels and Create Posts; `scripts/discord_live_check.py` checks them on your server. Discord's limits (500 channels, 50 categories) stop the mirror, which the Admin page can resume.
- **Automations that deliver to Discord live in a forum thread:** a schedule or a hook whose `deliver` is `discord` or `both` now
  has one thread in its automation's forum, and nothing in `#general` (no message, no thread under one). When a run starts the bot
  posts a line with the thread's link in `#notification` (a new routed category, **Automation started**, on the Admin page's
  Discord tab); the run's questions, reminder and end are written in the thread, where you answer, and the thread stays. Choosing
  `discord` or `both` switches **Show in history** on (the forum is made from it); migration 0015 does it for the automations that
  already deliver to Discord, and brings back the conversations that switch had archived. The **Discord thread** pack is not offered
  to such a run; the others keep their `#general` thread.
- **Archive:** a conversation can be archived next to its Delete button: it is kept whole and can be read, and takes no new message.
- **One automation list and form:** schedules and hooks share one list on the Automation page and one **New automation** button; its first step says what sets it off (at a time, or one of the events) and the steps after it show what fits that choice. A GitHub repository is picked from the ones added on Connections. The API is unchanged.
- **Hooks on GitHub:** a hook can wait for a pull request opened, merged or closed (`github.pull_request`) or a push to a branch
  (`github.push`) in the repositories you added. GitHub cannot call Clara, so they are found by a poll
  (`CLARA_GITHUB_POLL_SECONDS`), only while a hook waits; nothing is replayed when a hook is made, and a stop loses and repeats
  nothing. The Connections page says since when each repository's pull requests and pushes are looked for. Every change a hook's run makes on GitHub asks you first. `github_read` gained a `diff` action (a pull request's or a
  commit's changes).
- **Folders on your computer (web chat, Chromium browsers):** the **+** menu's *Folder on this computer* lets the browser open one folder
  for a conversation; Clara walks and reads it with `folder_list`, `folder_find`, `folder_grep` and `folder_read`. The server never reads your
  disk: it asks the page for each call, through the rule gate, and the page answers (read-only, with a budget of file content, `folder_budget` and
  `folder_budget_max`). Hidden files (a dot name in the path) and files a `.gitignore` ignores are listed but ask before they are read, and a card
  can *Allow for this conversation*; such a request is shown to the web only and never sent to Discord. A name pattern is matched without a regular
  expression, and a regular expression of `folder_grep` runs in a worker that is ended after 2 seconds. New: schema version 20 (`folder_grants`,
  `conversation_allowances`), the gate classes `folder_read` and `folder_sensitive`, the answer `allow_conversation`, `npm test` in `web/`.
- **Her questions on the desktop island and the phone:** `ask_questions` is also offered to a `script` token that may answer approvals (the Windows
  island and the Android app, in the separate `clara_coucou` project), which show the questions of every chat and send the answers back. New route:
  `GET /v1/questions`.
- **Before 1.0, a review:** a search that starts inside a hidden folder asked for nothing; the pending requests that name a file of your computer
  reached Discord's `/approvals`, the island and the phone; *Allow always* on such a request made a rule for every folder; a time service whose
  firing kept failing ran thousands of passes a second (it now backs off, 1 s up to 30 s); Gmail repeated a send after a 503 (only reads are
  repeated now; a 429 is still retried); `deploy/install.sh` put the secret key on a command line while it made the first tokens (it is in the
  environment now); an empty chat with no default model says so and links to Models. A rehearsal of the update (real releases, real launcher,
  a stand-in for GitHub) found that no update could ever succeed: the new release's virtualenv was built in a `.partial` folder and renamed,
  which left its scripts pointing at the old folder, so the preflight failed with "No such file or directory". It is built relocatable now. The
  same kind of rehearsal on a real Ubuntu machine, under systemd, found more: the watchdog was not fed after two minutes (the 10-minute and
  hourly loops counted as stalled), so systemd killed the server about 4.5 minutes after every start; a server that exited for an update told
  systemd the unit was stopping, which left it "deactivating" and killed after 180 s (a server run by the launcher no longer says it); the unit's
  `ProtectHome`, `ProtectKernelLogs` and `PrivateTmp` broke rootless Podman (no image pull, then no sandbox after a boot or a restart), so they are
  out and `InaccessiblePaths=/home /root` closes the same doors; and
  `scripts/build-release.sh`, `scripts/build-web.sh` and `deploy/install.sh` were committed without the executable bit, so CI and the release
  workflow failed with "Permission denied". `deploy/install.sh` also stopped on a fresh Ubuntu 24.04 (no `/etc/sysusers.d`), failed when the
  release was unpacked in a home directory (the `clara` user cannot enter it), and ran its final `clara doctor` without the secret key. The documented sandbox image step did not give scripts the image name Clara looks for
  (it tags it now); a rolled-back update left the failed release's image set (the old one is put back); the success of an update was only reported
  at the next restart (now within a minute); GitHub's rate limit is named as such (it used to read "HTTP 403"); and `-rc` tags are published as
  prereleases. The sandbox failed at the first real script, on any machine (a CI run and a local reproduction): Podman copied the workspace's
  `.git` into the 64 KiB tmpfs that is meant to hide it, a fresh repository is more than that ("No space left on device"), and the readiness
  check, which mounts no tmpfs, said "ready". The tmpfs is created empty now (`notmpcopyup`), which is what the documentation always said. A second rehearsal, on a
  one-core machine, found that the first script after a new image was installed ran for minutes and was killed by its own timeout, again
  and again: with `--userns=keep-id` this Podman copies the whole image the first time it starts (196 s for 684 MB, then 2 s). The readiness check
  now starts the image with the options of a real run, over a throw-away workspace with a `.git` bigger than the tmpfs, and is given the time
  (scripts are off until it is done); an update does the same with the new image before it restarts, and removes the sandbox images older
  than the running one and the one a rollback returns to (three updates had left 3 GB). Podman is started from `/`, so a `clara doctor` run
  from a home directory `clara` cannot enter no longer fails with "cannot chdir"; the documented image step and the installer's closing text
  say `cd /`; `clara doctor --pull` says what to do for a `localhost/…` image name instead of trying to pull it from a registry that is not there;
  a hand-run `clara doctor` points to the `clara` alias when it lacks the secret key; and it checks the image the server runs (the one the
  last release pinned) and not only `CLARA_SANDBOX_IMAGE`, so it no longer says "PASS" in 4 s on an image whose first start takes 3 minutes.
- **New settings:** all of them (see FEATURES.md, section 14). New here: `CLARA_MAIL_POLL_SECONDS`, `CLARA_GITHUB_POLL_SECONDS`; the runtime settings `discord_routes`, `mail_notify` and `mail_notify_senders`; the secret
  `gmail_refresh_token`; the alert `gmail`.
- **Migrations:** schema version 20 (0020: the folder grants and allowances; 0019: a conversation no longer has a parent, the sub agents are gone; 0018: the special tools a project's new conversations start with; 0017: the progress of a QCM; 0016: the Mail pack; 0015: automations that deliver to Discord are shown in the history; 0014: the Brave Search connection; 0013: the Discord mirror and archived conversations; 0012: where an automation's result goes; 0011: where the GitHub poll had reached, `github_cursors`; 0010: a hook's own history group, the project made for each hook goes when it was empty; 0009: hooks, the tables `trigger_events`, `triggers` and `trigger_runs`; 0008: Gmail as a connection, which rebuilds `connections` and keeps every repository and Drive file you added, and where the new-mail notifications stopped; 0002: a model you showed or hid yourself is told from one you never decided about; 0003: the daily recap's days; 0004: tool packs, the new fields of schedules and their runs, the files Clara made on Drive; the recap's table is kept for one start so its days become runs; 0005: which projects and schedules list their conversations in the web history, all off at first; 0007: `attempts` of a schedule, 3 by default).
