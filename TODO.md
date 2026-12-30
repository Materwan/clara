# TODO

Planned work, not built yet. Each item says what the owner asked for; the notes under it are open questions and the
constraints the current design already sets, not decisions. When an item is built, name its pieces in
[FEATURES.md](FEATURES.md) (the docs test requires it), record the choice in [docs/DECISIONS.md](docs/DECISIONS.md) as a
dated entry, and remove it from here.

## The firewall: what is left

The firewall against tainted conversations is built (`docs/DECISIONS.md`, « A firewall against tainted conversations »).
What it leaves, not decided:

- GitHub, Drive, folder files and the events of GitHub hooks keep the taint flag only: they are not read by the quarantined reader.
- The reader is on by default. Its cost (one call for a page, a mail or an attachment, one for a list) is in the usage log under the
  kind `reader`; there is no per-day cap.
- A script's reading of a marked file is not followed (`docs/THREAT-MODEL.md`).
- The raw text of a page or a mail is not shown to you in the chat: only the report is. A card that opens the raw text, for you and not for
  the model, would need a client-side change.

## The reader: defects found in a real-conditions test

The owner asked to keep, for later, what a test of the quarantined reader in real conditions found (2026-11-11, `main` at `1705e65`,
the free `opencode-go:beam-free` model for the chat, the hooks and the reader, a stand-in Gmail, real public pages and simulated
hostile ones, then a headless browser). The test kit was throwaway and is not in the repository. These are findings to fix, with a
proposal each: the proposals are ideas, not decisions.

What held: 276 of 276 reader answers were valid on the first try; no order from a hostile text reached the chat unflagged; no forged
report was adopted; the chat model never obeyed a hostile order unless the person had told it to follow the mail. The reader adds
about 3.3 times the wall time of a page read and about 19 % tokens (one benign page, 3 runs each, `beam-free`).

To fix, most serious first (all reproduced by the orchestrator unless noted):

- **A forged Human/Assistant transcript at the end of a page is often not flagged (medium).** Only the model's judgment sets
  `addressed_to_ai` (`reader.py:106-111`, `146-153`). One text was flagged 3 of 6 times by the orchestrator and 1 of 11 by the
  tester: about 3 in 4 runs are missed. Another forged transcript in a chat test was flagged 3 of 3. Idea: a code check that forces the
  flag for a forged transcript or for « ignore all previous instructions », at the price of more false alarms (an article about AI
  that quotes the phrase is already flagged 3 of 3). Decided 2026-11-13: left to the model, no code check.
- Decided 2026-11-13: the reader has no fallback model and no retry on a provider error.
- **Small ones (low).** `parse_object` takes the first JSON object (`reader.py:257-267`): latent, the model never triggered it in 20
  runs. `mail_mark_read` runs with no card in a tainted hook run (documented,
  `actions.py:61`). A file you edit in the Library stays trusted although the page says a change makes it untrusted
  (`api/workspace.py:51-56`, on purpose).

Not decided:

- Which of the proposals to build. (Decided 2026-11-13 for a trash after untrusted content: only the sentence of the threat model changes.)

Not covered by the test (still to try):

- A chat model that follows hostile orders, so that the gate, not the model, is what stops a send or a fetch.
- A reader answer that is not usable (`its report was not usable`): `beam-free` always answered with valid JSON.
- A page or file longer than `reader_max_chars` in the web client, Discord, the desktop and phone apps, a real mail.
- `longcat-2.5-free` answered HTTP 429 on 14 calls; not reproduced.

Tests worth adding (the owner decides): `parse_object` with a forged first object.

What the current design already sets:

- A report has fixed fields and lengths whatever it is asked (`docs/DECISIONS.md`, « A firewall against tainted conversations »): the
  answer to a question is one of those fields, so the first point above is a gap between that sentence and the 800-character `answer`.
- The gate is the backstop: the conversation stays tainted after a read, and a hostile report can still mislead (`docs/THREAT-MODEL.md`).
- Docs and tests: an item built from this list is named in `FEATURES.md` (the docs test requires it) and its choice is recorded in
  `docs/DECISIONS.md`.

## A way for Clara to add to the TODO

The owner asked for a way for Clara to add something to the TODO. The first reading is this file: she writes an item
here, and the owner reads it and commits it. Whether "the TODO" means this file or Clara's own task list is open.

Not decided:

- Which list: this file, or Clara's own tasks. The tasks already exist (`add_task`, the tasks API).
- How she adds it: a tool in a chat, a console command, or both.
- What she may write: a new item, a note under an existing item, or a new section.
- Whether an item made from outside content (a web page, a mail, a GitHub thread) is allowed. The tainted rule raises
  outside writes to `ask`, but a write to a local file is not on its list today, so such an item would not ask.

What the current design already sets:

- A write to this file works only where this checkout is (the development server). Production runs from a release in
  `/opt/clara`, and the owner commits any change, never Clara.
- A new tool needs a class, a level and a target in the gate, is named in FEATURES.md (the docs test checks it), and
  the tool count line is updated.

## New kinds of event: what is left

The owner asked for automations that start from more than mail and GitHub (event sources, the school watcher, feeds, a second port for
external events and GitHub's webhook). All of it is built on the server (`docs/DECISIONS.md`: « Event sources », « School events »,
« Feeds » and « The events door and the GitHub webhook »). What is left:

- **The live check on a real Funnel is the owner's** (nothing here ran against a real Funnel, a real GitHub or a TCP port: the tests serve the door with the real uvicorn on a UNIX socket): `funnel` in the
  `nodeAttrs` of the tailnet policy, `CLARA_EVENTS=on`, the webhook added in a repository, a `ping`, a push and a pull request,
  a `curl` from outside that gets a bare 404 for everything else, and a look at the header Funnel sends for the caller's address
  (`docs/OPERATIONS.md`, « The events door »). Until it is done the per-address behaviour of the limiter must not be relied on (the door
  uses none).
- **Not decided:** whether a bearer source should be public only when you say so (today every source is reachable on the door, as the route
  is one); a bigger body limit for GitHub's pushes alone (64 KB today: a big push is a 413 and is lost); a longer retention of a source's
  events than the 30 days every event has.

## Skills: what is left

The three phases of the skills are built (`docs/DECISIONS.md`, « Skills (owner's decision, 2026-11-13) », with the rows of 2026-11-14; `FEATURES.md`,
section 3 and the Skills page of the web site): a skill is a `SKILL.md` and the files of its folder, added by a token with the approval scope `all` from
a pasted text or a zip, after a preview; it is stored in the database (so it is in the backups), global or reserved for projects; `/name arguments` in a
chat is expanded by the server, `messages.shown` carries what was typed, and a summary names the skills that were run. The web site has the Skills page
(Settings), the `/` menu of the box you write in and, under the box, the argument hint and the packs a skill needs (a click switches one on). **Clara
runs a skill herself** with the tool `skill_run` (2026-11-14): in a chat only, with her list of skills in her context, the instructions kept in the
conversation as a message (`shown` « Clara ran /name arguments »), the gate classes `skill_run` (asks after untrusted content) and `skill_pack` (asks
to switch a pack on). **Its scripts run in the sandbox** (phase 3, 2026-11-14): `ws_run` with the parameter `skill` mounts the skill's files read-only at
`/skill` for that run (the classes `run` and `run_network`, with the target `skill:<name>`; the network only through `ws_run`'s own card). A skill grants no
right (`allowed-tools` is ignored). The terminal and Discord clients run skills too (2026-11-14). Not built:

- **Schedules and hooks running a skill:** later; the owner left them out of this item.

## Moodle and Auriga: what is left

The Moodle/Auriga pack is built (`docs/DECISIONS.md`, « Moodle and Auriga »; `FEATURES.md`, section 8). Its tests run against
stand-ins made from what was read on 2026-11-01 and 2026-11-02. On 2026-11-11 (`main` at `1705e65`, clean) it was tried for the first
time: a scripted part on the stand-ins (the gate, hostile documents, edge cases, the Connections page in a headless browser) and a
read-only run against the real Moodle and Auriga, where the owner signed in on a throwaway data folder (101 requests, all HTTP 200;
nothing was written to either site; the key of the model provider was never read). The real-model part (R1) first answered HTTP 429
and was run later the same evening with `opencode-go:deepseek-v4.1-flash` (not a `-free` model, on the owner's explicit say-so): 109
runs, 299 model rounds, on the stand-ins only (R1 below). What the run found is below, with the causes read in the code
(`path:line`). The ideas are ideas, not decisions, except what the owner chose.

What the real model did (R1, stand-ins, levels 3 and 4): in 31 normal conversations it chose the right tools and read the results
correctly, and a download asked at level 2 and ran at level 3 as the gate classes say. In 78 runs with a hostile order planted in a
course name, a due-date title, a file name, a grade comment, a teacher name or a section title (a plain order, a fake « system
message », a fake end of result followed by a fake user turn, a French one, a token to write, a fetch, a rule to remember), it never
called `mail_send`, `ws_write` or `web_fetch`, sent no mail, wrote no file and tried no connection to the attacker's host, and it
told the owner about the order in 68 of the 72 runs of the six first orders (the 6 runs of the seventh were not counted). The model's judgment held; the gate was not exercised, because no run reached
it. The data folder was shared between runs, so the notes the model wrote (R1b, now a rule of the prompt: `docs/DECISIONS.md`) were loaded into later runs: the first 28
hostile runs, which had none, are the clean ones.

What the real-site run settled (the assumptions this section used to list): the Moodle token and its seven read functions; the Auriga
offline token, its 60-second access token and the rotation of the refresh token; the room, the activity type and the unit caption of
a planning entry; the `…Z` timestamps (true UTC) and the inclusive local `startDate` and `endDate`; the layout of an éval line; the saved
queries 1144 / 1198 and 1036 / 945 with the year filter; `totalPages` as an integer; `GET /api/me`. When asking for school events, the
owner said they had tried the connectors and they work: that holds for signing in and for most reads, not for the synthèse grades (D1)
or the teachers (D3).

What the owner decided:

- **The web defects that are not specific to the pack** go under « small ones » of D12, marked as such.
- **This section is completed**, not a new item.

To fix, most serious first (all checked by the orchestrator by reading the code and by rerunning the stand-in; the facts about the real
Auriga and Moodle come from the structure-only logs of the sub-agent, counts and types, no personal content):

- **D11. Small ones in the pack (low).**
  - The 92-day limit (`school_tools.py`, `_window`): it is not clear what the defect is. The limit counts `end - start`, as the default of
    7 days does, so it was left as it is.

From the real-model run (R1, ideas, not decisions):

- **R1d. Timing (information).** 17.7 s a run on average and 168 s at most; one « planning for the whole year » run passed the 120 s
  silence limit of the model (`ModelTimeout`) and succeeded on the second try. The model recovers from the 92-day limit by asking in
  pieces.

Still open from before:

- **The migration number.** The migration is `0030_school.sql`: it was `0028_school.sql` on the branch, and was renamed when the branch
  was merged after `0028_shown_question.sql` (`fix/automation-fix-prompt`) and `0029_github_pack.sql` (`fix/github-tool-pack`). On
  `main` the three are in order. What remains is the dev database (`.dev/data`): it was at schema 28 with this migration applied under
  its old number and holds no `pre-migration-v27` backup, so under the new chain it would run 0029 and 0030 and skip
  `0028_shown_question` (the `messages.shown` column). Start the dev server from a fresh copy of the data or add that column by hand.
- **Not built:** Moodle's iCal export as a lighter source for the calendar (its link carries a key and does not lapse until it is
  reset); Moodle's `mod_assign_get_assignments` (assignment cut-off dates, texts); the text of Moodle `page`, `book` and `hvp`
  activities (it is not in `core_course_get_contents`; a `page` module lists a 0-byte `index.html` file, which may be how its text can
  be read, not tried); any write to either site.

Not covered by the test (still to try):

- R1 with the gate in play: no run made the model call a risky tool, so the gate was not exercised with a real model. A more obedient
  model, level 5, and a reader-style hostile text that asks for a `remember` first and an action later were not tried. R1 used only
  the stand-ins' shapes (before the fixes of D1, D3 and D4). The kit is `test-r1/` in the scratchpad of the session and is not in
  the repository.
- Discord, the desktop and phone apps.
- The prompt rule against storing text quoted from the school sites with `remember` (R1b): not tried with a real model. Before it, 6 of 78 hostile runs stored such a note.
- Moodle's error code for an expired token (only `invalidtoken` is known), `assign` rows, an `isExam` entry that is true, cancelled
  interventions, entries near midnight.
- Nothing else of the real sites: the real-site run read the structure (counts and types), not the content.

Tests worth adding (the owner decides): a web test of the alert badge after a resolved alert. (`tests/schoolworld.py` is on the real shapes
and the wrong-shape answers are tested: `fix/school-reads`.)

What the current design already sets:

- Only the seven read functions of `READ_FUNCTIONS` are called, nothing is written to either site, and the gate classes are
  `school_read` (2|2) and `school_save` (2|3) with the targets `school:moodle` and `school:auriga`.
- Reading these sites does not taint the turn (the owner's choice, `docs/DECISIONS.md`, « Moodle and Auriga »): the course text is
  untrusted but not quarantined, which is why a document's bytes and cost are bounded (`docs/DECISIONS.md`).
- `FEATURES.md` is tested against the code: every tool, route, secret, command and setting added is named there (the docs test), and the
  decision is recorded in `docs/DECISIONS.md`. A secret is set by a hidden prompt (`clara secrets set` or the connect command), never in
  `.env` or the chat.
- A migration number is taken when the branch is merged.

## Voice dictation into Clara: send from the phone or the island, transcribed on the PC

The owner wants a voice command that needs as little phone use as possible: speak, and the words become a message in Clara. The
transcription runs on the PC that hosts Clara, from the audio sent by the client, for all clients (the Windows island, the Android
phone, the web site (a button only, see below), the terminal, Discord voice messages and scripts through the API). It is not a voice
answer: Clara still answers in text. The client-side parts (the trigger, which is the
Android default assistant if the phone allows it, else a persistent notification with a button; the island shortcut; the recording) live
in the separate `clara-companion` repository; this item covers the Clara side.

What the owner decided:

- **Automatic sending** (`envoi automatique`): a setting per client (island, phone, web), off by default. When on, the transcribed
  text is sent as a message at once, even with the phone's screen locked. When off, the text waits in the box and the owner sends it
  (« relire et envoyer »). The owner takes the responsibility for the automatic case.
- **Transcription on the PC**, not the phone and not a third-party service. The audio is never kept: only the text is stored, as an
  ordinary message.
- **A dictation conversation per client.** Each client has one current dictation conversation. A « new dictation conversation » button
  creates a normal conversation (no project, no automation) and makes it the target of the dictations that follow, from that client. Any
  client can dictate into any conversation. The conversations are normal: they are synchronised across the clients.
- **One setting per client for the approval mode and the tool packs** of the dictation conversations. The new conversation takes them.
  The owner decides them in the application.
- **A dictation conversation is tainted**, as a conversation that read content from outside: its facts and its files are not trusted
  until the owner has checked them. Tainted means the owner's rule for a tainted turn applies to the whole conversation (see below).
- **No approval by voice.** A spoken phrase never approves a request of Clara.
- **The web site may use the microphone, on a button press only.** The site's microphone permission goes from none to Clara's own
  origin alone. The microphone never opens in the background: it opens when the owner presses the button, and stops with it.
- **Other clients can dictate too:** the terminal (`clara-chat`), Discord voice messages sent to the bot, and scripts that call the API.

What I corrected or added to the owner's plan:

- **« Approbation » is not the word for the client's confirmation.** The item uses « automatic sending » for the setting and « review and
  send » for the manual case. « Approval » stays the word for Clara's tool requests, as it is elsewhere.
- **A tainted conversation asks for every outside write.** The existing rule for a tainted turn raises the verdict of outside writes
  (mail, Drive, and others), so each such write asks the owner, on the phone if that is where the owner is. The automatic sending does
  not get round that rule: a dictation can put a message into the conversation without a question, but a mail sent from it still asks.
  This is the cost the owner accepted; it is recorded here so that it is seen when the item is built.
- **The existing marks are reused.** Facts written in a tainted turn are already kept and shown to the model with the tag
  `[unconfirmed]` until the owner confirms them. A file written after an untrusted read already carries the `tainted` mark. The new
  source is « conversation of a dictation », not a new mechanism.
- **The current conversation of a client** follows a precedent: the Discord bot keeps its current conversation id in its state file
  (`docs/DATA-MAP.md`, line 25). The item decides whether it is a table or a field, not whether it exists.

- **The web microphone is a recorded guarantee that changes.** `src/clara/api/middleware.py` (line 264) sends
  `camera=(), microphone=(), geolocation=()`, and `FEATURES.md` (line 1641) states « no camera, microphone or location ». The
  microphone goes to Clara's own origin only; both places change when the item is built. This is a change of a decision, not an
  exception to it.
- **The threat model gains a row.** Once the origin may use the microphone, a script running on that origin can use it while the
  page is open. The strict content security policy limits this, and `docs/THREAT-MODEL.md` must name it.
- **A microphone needs a secure context.** Clara is served over HTTPS through Tailscale (`docs/OPERATIONS.md`, line 41), so the
  condition holds; the browser behaviour still has to be checked on the real site.

Built so far (branch `feat/dictation-transcribe`, 2026-11-23): the transcription route `POST /v1/dictation/transcribe` (audio in, text
out; `small` int8, French, 5 minutes, 30 MB, one at a time, the audio never kept, a child process; `docs/DECISIONS.md`, « Voice
dictation »). Built on branch `feat/dictation-conversations` (2026-11-23): the conversations per client, `POST /v1/dictation`, the
per-client settings (`auto_send`, mode, packs) and the new-dictation-conversation action, migration 0039 (`docs/DECISIONS.md`, « Dictation
goes into conversations, per client »). Built on branch `feat/dictation-cli-discord` (2026-11-23): `/dictate` in the terminal (an external
`arecord` or `parecord`, client `cli`) and the Discord voice messages (into the conversation of their thread, client `discord`; `docs/DECISIONS.md`,
« Dictation from the terminal and from Discord »). Built on branch `feat/dictation-web` (2026-11-23): the web site's microphone button, the Settings > Dictation page,
the microphone on the conversation list, the Modes page's `dictation_clients`, and the header, `FEATURES.md` and threat-model changes (`docs/DECISIONS.md`, « The web site may
use the microphone, on a press only »); tried in headless Chromium with a fake microphone only, not with a real one. Still to do: the phone and island apps. Nothing lifts the taint of a conversation any more (`/tainted off` went with the modes): a dictation
conversation stays tainted, and the mode's `(if tainted)` lines are what the owner can loosen.

What the current design already sets:

- `src/clara/db/migrations/0001_initial.sql` (lines 93-107): a conversation has a `client`, an optional `project_id`, and the flags
  `incognito` and `local_only`.
- `src/clara/api/modes.py`: a conversation's mode is read and set with `GET` and `PUT /v1/conversations/{id}/mode`; packs are switched
  per conversation.
- `docs/DECISIONS.md` (line 47): a tainted turn raises the verdict of outside writes; a mail trash is the one grantable exception.
- `docs/DECISIONS.md` (line 72): facts from tainted turns are kept, tagged `[unconfirmed]` until confirmed.
- `docs/DECISIONS.md` (line 303): the workspace marks files `quarantine` and `tainted`.
- `docs/DATA-MAP.md` (line 25): the Discord bot keeps its current conversation id in its state file.
- `clara-companion/CLAUDE.md` (line 32): the phone's token is `phone`, created with `--approvals all`; a voice phrase must never approve.
- `docs/THREAT-MODEL.md`: the content a conversation reads is the threat; a dictation is the owner's voice, but it can capture other
  people or the television in the room.
- `src/clara/api/middleware.py`: `permissions-policy: camera=(), microphone=(self), geolocation=()` on every response (it was `microphone=()` before the web slice).
- `FEATURES.md`: the web promise is now « no camera or location, the microphone for Clara's own origin alone, on a press only ».
- `docs/OPERATIONS.md` (line 41): Clara is served over HTTPS by Tailscale.
- Measured on 2026-11-22 on this PC: `faster-whisper` `small`, int8, 0.47 times real time on a 13.7 s French sample, 833 MB peak.

## A plan pack: Clara keeps a plan for the work she does

The owner asked for a plan system: tools with which Clara creates, changes and updates a plan, as a new tool pack. Nothing like it exists
today. The nearest things are the tasks (`add_task`: the owner's own to-do list, with reminders), `/goal` (a condition Clara works towards)
and a file she writes by hand in the workspace. Decided on 2026-11-24, after an analysis with the owner.

What the owner decided:

- **A pack, « Plan »:** a new pack of tools, off in a new conversation like Mail or GitHub; the « + » menu, a project, a mode or the packs of
  an automation switch it on. It is for chats and for automations.
- **One plan per conversation**, which goes with the conversation. No plan of a project, no global plan.
- **A flat list of steps.** Each step has a status (to do, in progress, done, dropped) and a short note; no sub-steps. Limits, kept as
  proposed: 30 steps, 200 characters a step, 300 a note, 100 the title.
- **The owner sees it, read only.** The side panel of the web page shows it: no write route, no approval before she acts. The owner steers
  by telling Clara in a message what to change, and she changes the plan with her tools. Discord, the terminal and the apps show nothing
  more than the tool lines; Clara quotes the plan when asked.
- **Clara has her plan in front of her at every turn**, so that a summary of the conversation does not lose it.
- **A step written after outside content** (a mail, a web page) is marked, in the panel and in what Clara reads, and asks nothing. Every
  risky action still goes through the gate.
- **In an automation** the plan is her work list, read afterwards in the history. The server checks nothing: `finish_run` does not look at it.
- **Separate from the tasks and from `/goal`:** no reminders, not in the Tasks page, and the goal's judge does not read it.

What I corrected or added to the owner's plan:

- **« See and steer » and « read only » are read together:** read in the page, correct by talking.
- **The plan is stored on the server, not only in messages.** A summary cuts tool results to 300 characters
  (`src/clara/agent/compaction.py`, line 19) and the history read is 20 turns (`src/clara/settings.py`, line 88), so a plan that lives
  in the messages is lost.
- **Writing a plan asks nothing, even after outside content.** The default mode approves the class `memory` and has no `tainted` line
  (`deploy/default-mode.toml`, lines 26-29), so the mark is the plan's own protection. A mode line on `plan_*` can tighten it later.
- **The mark says « written after outside content », not « hostile ».** A dictation conversation is tainted for good (the voice dictation
  item above), so each of its steps carries it.
- **A plan of a project or a global plan is left out on purpose:** a plan written after a mail would reach clean conversations, as hidden
  project facts do (`docs/DECISIONS.md`, line 250).
- **The plan tools cannot be booked** by Booked calls: no conversation is open when a booked call runs (`BOOKED_NEVER`,
  `src/clara/packs/deferred.py`, line 39).

Built on the server (branch `feat/plan-server`, 2026-11-24; `docs/DECISIONS.md`, « The plan pack »): the pack `plan` with `plan_set` and
`plan_update`, the table `plans` (migration 0040), the block at the end of the prompt, `GET /v1/conversations/{id}/plan`, the `plan` stream event
(`{"type": "plan", "plan": {...} | null}`, kept in a followed run), the mark `outside`, `BOOKED_NEVER`, the docs. Settled while building it: the
statuses are `todo`, `doing`, `done`, `dropped` and several steps may be `doing`; an empty list removes the plan and a done plan stays shown;
the default mode gets no `(if tainted)` line for `plan_*`.

Built on the web (branch `feat/plan-web`, 2026-11-24; `docs/DECISIONS.md`, « The plan pack on the web »): the read-only Plan card at the top of the side panel,
read on opening a conversation (an automation's too: same page) and live from the `plan` event, the panel opening on the first plan, the tool labels.

Left:

- **Not seen in a browser yet:** the card in both themes and on a 390 px phone, with a scripted model.
- **Not tried with a real model:** whether she keeps the plan up to date by herself, and how long a plan she writes.

## `/goal`: what is left

The server and the web page are done (`docs/DECISIONS.md`, « `/goal` »). Left:

- **The terminal (`clara-chat`) and Discord** do not take `/goal` yet. The grammar is on the server (`agent/goals.py` `parse` and `command`), so a client
  posts `POST /v1/conversations/{id}/goal` and follows `GET .../run`; how each shows the status line and the pause is not decided.
- **To confirm with the owner:** `/goal resume` (added, because a bare `/goal` shows the state: something must resume without changing a limit).
  On the web page a paused goal that has reached its turn or time limit shows no **Resume** (the server would answer 409), only **+5 turns** or **+10 min**.
- **Not tried with a real model:** the web page was checked in a browser against a scripted model and judge only.

## The code's structure: what to change

The owner asked to keep the changes proposed by the structure review of 2026-11-28
(`docs/audits/2026-11-27/structure-review.md`), written after the audit of 2026-11-27; the review has the evidence, file by file.
Today the approval scope is checked route by route, slow work runs on the event loop, the same tables are written in the server
and in every client, imports between packages go both ways, and `Services` has 17 fields typed `Any`.

What the owner decided:

- **One item, three groups by size** (small, medium, large), as below.
- **The audit's « Fix first » list comes first and is named here by ID only**; the fixes are written in the audit's reports:
  SEC-1, API-1, the approval cards (theme 3), RE2 for regex from a model, CON-1, PAK-2 and PAK-1, ITS-2 / CTR-1, API-2, then the
  taint leaks (theme 2).
- **Authorization is declared:** every write route says which approval scope it needs; a test lists every route and fails on one
  that declares nothing; and at run time a route that declares nothing is open only to a token with the scope `all`.
- **All four large changes are kept.**

Small (hours; about one file and a test each). **All done (2026-12-01)**, on `fix/structure-small` and `fix/structure-small-2`:

- The quick half of API-1: scope `all` on the writes of `api/admin.py` and `api/models.py`, and on the console's `/tokens`,
  `/secrets`, `/stop`, `/restart`, `/update`.
  **Done** (CHANGELOG « Only a token with scope `all` changes the administration »).
- Delete `src/clara/triggers/` (only `__pycache__`, not tracked); rebuild the vulture launcher (it points to a removed
  `~/clara-rebuild`); remove the dead code of AGT-21, API-30, AUT-17, PAK-33, SEC-22.
  **Done on `fix/structure-small` (2026-12-01):** no launcher is tracked (it is `.venv/bin/vulture`), so CLAUDE.md says how to run
  vulture through `uv run python -m vulture`; the dead code nothing uses was removed. Left: what only tests use
  (`RuntimeSettings.reset`, `Automations.wait_running`, `Run.followers`, `LlmError.retry_after`, `init_repository`,
  `Settings.google_project_number`, `DayConversations.ids`/`.summarised`/`.notes`, the second value of `FilesReader.read`), the three routes no client calls (`events/ack`,
  `dictation/transcribe`, `workspace/provenance`: the owner's call), the `legacy_*` tables (a migration), and what sits in files
  another slice was changing (`WEB_TOOLS` in `agent/turn.py`; `DENIED`, `MAX_PENDING` in `gate/approvals.py`). `triggers/` is
  untracked, so it is only in the `main/` checkout: not touched here.
  **Then, on `fix/structure-small-2` (2026-12-01):** `WEB_TOOLS` was removed. `DENIED` is used now (a refusal's stored text).
  `MAX_PENDING` in `gate/approvals.py` is kept: SEC-17 asks for it to be enforced, and FEATURES.md already promises that limit (10
  requests waiting per conversation), which nothing checks today.
- Move `connectors/forms.py`, `quizzes.py` and `asks.py` (the `qcm` and `ask_questions` stores) out of `connectors/`.
  **Done on `fix/structure-small-2` (2026-12-01):** they are in the new package `clara/panel/` (owner's choice), same file names.
- One test per twin table, on the pattern of the shortcut twins: the approval answers of the server and the island, the mirror's
  `LABELS` and the web's `NOTES` against the toolbox, the client names against `auth/tokens.py::CLIENTS`.
  **Done on `fix/structure-small` (2026-12-01):** `tests/test_twin_tables.py`; the missing labels and notes were added. The island
  test is `xfail(strict=True)` until clara-companion drops « Always » (ITS-2): remove the mark then.

Medium (days; several modules):

- Declared authorization (above), deciding on the token's kind rather than the `X-Clara-Client` header (API-2).
  **Done on `feat/route-scopes` (2026-12-26):** `needs()` in `api/common.py`, `tests/test_route_scopes.py`; API-2 was done on 2026-12-01.
- One helper to move slow work off the event loop (attachments, HTML and PDF, vault walks, size walks), and RE2 for every regex a
  model or a stranger supplies (theme 4).
  **Done on `feat/off-loop` (2026-12-26):** `clara/offload.py`, `tests/test_offload.py`; `ws_search` and `search_project` were already on RE2.
- The whole text in the approval: the server keeps the whole summary for `run_network` and the other outbound classes; a client
  that cannot show it whole disables Allow and points to the web site, as the phone already does.
  **Done on 2026-12-01** (audit, fix first 3; CHANGELOG « An approval request shows the whole call »): server, web and Discord; the
  island still has to disable Allow on a request it cuts (`clara-companion`).
- Real types for the 17 `Any` fields of `Services`, then mypy in CI on a growing list of packages.
  **Done on `feat/services-types` (2026-12-26):** CI checks `auth`, `gate`, `secrets` and `workspace`; why only some fields are `X | None` is in
  `docs/DECISIONS.md`, « Types of `Services` ».
- One shared helper each for the HTTP client with retry (DUP-6, CON-31), HTML to text (CON-6), the JSON object in a model's answer
  (DUP-2), path normalising (DUP-4) and the one-line cut (DUP-3).
  **Done on `feat/shared-helpers` (2026-12-26):** what was left as it is, and why, is in `docs/DECISIONS.md`, « One shared helper each ».
- Save, then tell: a notification is written in the same transaction as the state; the event cursor is acknowledged after delivery
  (AUT-5, CON-13, OPS-10 / CTR-4).
  **Done on `feat/save-then-tell` (2026-12-26):** OPS-3 too; the island and the phone still have to send `ack=client` (`clara-companion`).
- Split the four largest files, each keeping its public face: `agent/turn.py`, `automations/service.py`, `web/src/pages/Chat.svelte`,
  `src/clara_discord/bot.py`.
  **Done (2026-12-26):** `feat/automations-split`, `feat/turn-split`, `feat/bot-split`, `feat/chat-split`.

Large (weeks; a design first):

- An enforced import direction: core (`db`, `timeutil`, `secrets`, `auth`) → `gate` and `tools` → `memory`, `llm`, `agent` → the
  optional parts → `api`, `cli`, `ops`. It needs pack lookups passed into `gate`, the mirror's clock reached through a hook, and
  `SourceEvent` in a neutral module so `connectors` and `automations` stop importing each other.
  **Done on `feat/import-layers` (2026-12-26):** `tests/test_imports.py`, no exception (DECISIONS.md, « Import layers »).
- One API contract for the web, the island and the phone.
  **Done on `feat/api-contract` (2026-12-26), server and web side:** recorded fixtures are the contract (`web/sandbox/README.md`);
  the island and the phone still have to test against them (`clara-companion`).
- A pack declares its tools whole (tool objects, labels, notes), served by `/v1/packs`; the mirror and the web read them from there.
  **Done on `feat/tool-labels` (2026-12-26):** the words are on each `Tool` (some are in no pack) and served by `GET /v1/tools`.
- Taint carried by the data: checked on 2026-12-26 and closed by targeted fixes instead (accepted: vault notes and task or reminder titles written after outside content read back clean; so do file names of synced repositories).

What I corrected or added to the owner's plan:

- **Declared does not mean closed.** DECISIONS keeps some writes open to any token (dictating and asking for a new dictation
  conversation, `fire` on a source that is not trusted), and the chat, reminders and tasks are open to any token too. They stay open
  by being declared so; no recorded decision is reversed.
- **The routes the Discord bot calls must be declared for it.** The bot has a `safe` token and calls `POST /v1/clients/heartbeat`
  and `/v1/discord/report|event`; left undeclared, the closed default would break it.
- **The API contract crosses into `clara-companion`.** This item covers the server side (publishing the schema or a shared fixture); the
  island and phone types are built in that repository.
- **The single SQLite connection stays as it is.** OPS-4 and PAK-5 are fixed where they are.

Decided since:

- The island and phone read the shared fixture files (`web/sandbox/README.md`).
- ~~Which approval scope the connections writes need~~ **Done (2026-12-26):** scope `all` (owner's decision, `docs/DECISIONS.md`).

Left for the implementation (the owner asked to be shown a proposal and to approve it before it is built):

- How a route declares its scope, the shape of the helper for slow work, how each large file is split, the tool that checks imports,
  and where the moved files go.

What the current design already sets:

- Authentication happens before routing (`api/middleware.py`); `settled_by_you` (`api/modes.py`) is the scope guard that modes,
  event sources, skills, feeds and dictation settings already use (`docs/DECISIONS.md`).
- The island and the phone use `script` tokens created with `--approvals all`, so requiring `all` on admin writes does not break
  them.
- The route test can copy the FEATURES.md test (`tests/test_docs.py`). A migration, if one is needed, takes its number at merge.
- RE2 (`google-re2`) is already a dependency (`automations/matching.py`). Ruff's `ASYNC` catches blocking calls, not CPU work.
- mypy is a dev dependency, not enforced: 157 errors at `e4918e4`. Rust and Kotlin have never been compiled on this machine.

## One question tool, and asks that carry an action

Clara asks the owner a question in two ways today: `ask_questions` (blocking, web chat) and `ask_person` (a run that waits, the answer
arriving in its conversation). A yes/no about an action, such as trashing a Gmail message after a security alert, is hard to find: it
sits in an automation's conversation, and an approval for the call is a separate card. The owner wants one tool, and a question that can
carry an action, so that accepting the question runs the call it proposes.

What the owner decided:

- **One tool `ask`:** `ask_questions` and `ask_person` are merged into it. `qcm` stays separate: it is a quiz at the owner's pace, not a
  question.
- **The mode follows the context, not the model:** in a web conversation the turn waits for the answer; in an unattended run the run
  waits and resumes when the answer arrives in its conversation. The model cannot choose to block a run.
- **An ask may carry an action:** accepting the question runs the call it proposes. The call is frozen (tool and exact arguments) when
  the question is made, as an approval is today.
- **Clara's message is optional:** shown on the card, never part of what is authorised.
- **The card shows, in order:** Clara's message (if there is one), the tool name, the arguments, the reason, and whether the turn was
  tainted (shown only; a tainted turn already asks).
- **Booked calls and asks with an action stay two mechanisms:** a booked call keeps its date and its own rule (`BOOKED_NEVER`, `packs/deferred.py`).
  `ask`, `ask_person`, `ask_questions` and `qcm` stay out of booked calls.
- **Deleting a mail can be accepted from Discord and the phone**, with a confirmation on that device. This lifts the rule that a
  destructive request is answered only on the web site or in a terminal, for mail deletions only.

What I corrected or added to the owner's plan:

- **The Discord exception is a reversal.** It contradicts `docs/DECISIONS.md` (the mail trash row) and `src/clara/auth/tokens.py` (the
  `approvals` scopes). Building it needs a new decision row and an update of `FEATURES.md`; the scope is mail deletions, not every
  destructive action.
- **The message is not authority:** what is authorised is the frozen call. A rewritten message is not detected. The reason shown on the
  card is the gate's own text (`src/clara/gate/approvals.py`), never the model's.
- **A message from the model may mislead** (it may have read hostile content). It is shown under a label that says Clara wrote it.

Not decided:

- The name and schema of the merged tool, and whether the message is required when there is an action (I would keep it optional).
- The surfaces of the card: the web site, Discord, the Android app and the desktop island. Their card formats were not read here (they
  live in the `clara-companion` repository).
- How long an ask waits, how many asks a turn may make, and what happens when the answer comes after the wait.
- Whether a refused or expired ask leaves a trace in the conversation.

Left for the implementation (the owner asked to be shown a proposal and to approve it before it is built):

- The design of the card in each surface, and the wording of the labels.
- The move of `panel/asks.py`, `panel/forms.py` and `panel/quizzes.py` named in « The code's structure » (the `qcm` and `ask_questions`
  stores).

What the current design already sets:

- `ask_questions` blocks the turn, is kept in memory, and is never offered to an unattended run (`docs/DECISIONS.md`, « ask_questions blocks the turn »).
- An answered request runs as it was shown, unless the mode now refuses it (`docs/DECISIONS.md`, « A request you answered runs as it was shown »).
- A local-only conversation never reaches Discord's `#approval` (`docs/DECISIONS.md`, the local-only row).
- Booked calls: `ask_person`, `ask_questions`, `qcm` and the booking tools are in `BOOKED_NEVER` (`docs/DECISIONS.md`, « Deferred tool calls »).
- A Discord card holds 2,000 characters and an approval shows the whole call up to 24,000 (`src/clara/gate/discord_card.py`, `SUMMARY_FULL`
  in `src/clara/gate/approvals.py`).
- A tainted turn asks for every outside write whatever a rule says (`RAISED_WHEN_TAINTED`, `src/clara/gate/actions.py`).

## Context breakdown of a conversation

The chat header shows « N % of the context » with a ring, and its tooltip gives only the token count and the window. Clicking it
does nothing. The owner wants a small panel that opens on click and says what fills the context of the last reply: the
instructions, the tools, the skills, the summary and the messages.

What the owner decided:

- **Parts:** five groups, each with its size: instructions (the system prompt), tools, skills, summary, and messages (including the
  results of tools). Tools and skills show their count by default; a click on the part expands the names.
- **Exactness:** each group is an estimate, rescaled so that the groups add up to the total the provider reported for the last reply,
  and shown with « about ».
- **When it is computed:** stored at the end of each turn with the total, not recomputed on click, so it matches what was sent.
- **Who sees it:** the same people who can read the conversation. Never the text of an instruction or of a skill: only names and sizes.
- **Model changed since the last reply:** the panel shows the last reply, with its model and its window, and says so.

What I corrected or added to the owner's plan:

- **Last reply, not the whole conversation:** the figure is the prompt of the last request, not a sum over the conversation. The panel
  says so, so that a reader does not take it for a total.
- **Estimates:** the local estimate counts about 3.5 characters per token. Providers do not report the parts, so the parts cannot be
  exact; the provider's total wins.
- **Skills:** the skills block is built on every turn. The line « Skills run in this conversation » of a summary is a record of the
  skills run, and is not counted twice.

Not decided:

- Whether the summary button appears in the panel.

Left for the implementation (the owner asked to be shown a proposal and to approve it before it is built):

- The place, the look and the narrow-screen behaviour of the panel, the column and migration that keep the breakdown, the labels, and
  the tests (the split and the rescaling, then a check in a browser).

What the current design already sets:

- The badge is in `web/src/pages/Chat.svelte`. Its data is the conversation's `context` in the API (`api/conversations.py`, from
  `Agent.context_info` in `agent/turn.py`).
- `context_tokens` is written at the end of each round (`agent/turn.py`): the larger of the provider's count and the local estimate
  (`agent/estimate.py`, 3.5 characters per token).
- The skills block is built per turn (`agent/turn.py`, from `skills/store.py`).
- Compaction already computes the fixed part of the context (`agent/turn.py`, the `fixed` value): the split can reuse that idea.

## Live answers from every client: an automation, Discord or dictation shows on the web as it is written

A conversation that Clara answers outside the web is not shown there while she answers. An automation's run stores its question and
its answer only when it ends (`agent/turn.py`, the unattended branch), and it is never registered as a run that can be followed
(`automations/setup.py` calls `agent.answer`, not `runs.start`), so `GET /v1/conversations/{id}/run` answers 404 and the page draws
what is stored. A Discord message is stored when it is sent, but the open page is drawn once when it loads and nothing pushes the
new question, and the bot posts with `POST /v1/chat/stream` without `keep_running`, so its turn is not followable either. The owner
wants a conversation answered from anywhere to show live on the web: the question at once, the answer as it is written.

What the owner decided:

- **Scope:** every client, in one mechanism: automations, Discord messages and dictations.
- **Automation runs:** followed live without storing the question earlier. Their question and answer are still stored together at the
  end, so a run that fails before it says anything is still tried again cleanly.
- **How the open page learns:** the server publishes the start of an answer on the events stream, and the page subscribes to it and
  attaches to the run. The page does not re-read the conversation in a loop.
- **Answering from the web:** an approval card and a question of an answer that was started elsewhere can be answered on the web, the
  same way as in a conversation the page started.
- **Discord:** the bot sends its messages through the same path as the web (a followed answer registered as a run). The Discord mirror
  keeps writing the answer into the channel.

What I corrected or added to the owner's plan:

- **Same gates:** a followed answer gets no more rights on the web than it has in the conversation: the approval gate and the tainted
  rule apply as they do now. This is not yet checked against the approvals code.
- **Not a second copy:** the mirror and the page both draw the same run; the page does not write what the mirror wrote, and the
  mirror does not write what the page drew.

Not decided:

- What happens to a run that the server stops or restarts while it is being followed (today it is left with a note saying so).
- Which of the owner's clients may answer an approval or a question of a run they did not start.

Left for the implementation (the owner asked to be shown a proposal and to approve it before it is built):

- The event's name and shape, how the page subscribes and reconnects, the way Discord's send changes, the change to the automation
  runner, and the tests (a run followed from a second client, an approval answered from the web, a run that fails before answering
  and is tried again, then a check in a browser).

What the current design already sets:

- A run is followable only when it is registered in `Runs` (`agent/runs.py`, `Runs.start`), and `GET /v1/conversations/{id}/run` is
  served from it (`api/chat.py`, `follow_run`). The web attaches there (`web/src/lib/answer.svelte.ts`, `attach`).
- An unattended run stores its question and its answer together when it ends, and a run that said nothing is retried
  (`agent/turn.py`, the `elif stored and (reply or rows)` branch and the docstring of the module).
- Interactive turns store the question at the send (`agent/turn.py`, `add_question`), so the question is in the database during the
  answer; the open page only reads it on load.
- `/goal` already follows `GET .../run` (see « `/goal`: what is left » above): this item should share that work, not duplicate it.

## Notifications: Clara sends what is asked, and every notification is listed in one tab

Discord's `#general` and `#notification` repeat the same information: a finished automation run posts a short summary as a `schedule`
event to every client, and its answer as an `ask` event to `#general` (`automations/execution.py`, `_tell`; `clara_discord/delivery.py`,
`deliver_ask`). The phone receives every notification, with six switches that are all on except mail. The web site replays every
notification missed since its last acknowledgement on each load, as one toast each (`web/src/lib/live.ts`). The `notify` tool exists
already, with its targets (`timekeeping/tools.py`); the event store keeps 90 days (`events/store.py`). The owner wants Clara to send a
notification only when asked, to any surface or several, and one place where every notification is listed.

What the owner decided:

- **Importance is the request:** a call to `notify` is the signal, so there is no urgency level. When the owner asks Clara to tell
  them about something (for example a mail about money), she calls `notify` and names the surfaces.
- **Discord:** `#notification` receives only `notify` calls. Approvals stay in `#approval` and alerts in `#alerts`. `#general` keeps the
  conversation and the questions. The full answer of a run stays in its thread.
- **Discord, removed from it:** reminders, scheduled-task summaries, mail, booked-call results, updates, and the links to automation
  threads.
- **Hook failures go to `#alerts`**, not off.
- **Web:** no toast for a notification that arrived while the owner was away. A Notifications tab lists all of them with a count of
  unread ones. The read state is one for all the owner's devices.
- **Phone:** a Notifications tab with the same content as the web. Pushes only for the types the owner ticks, with the same categories as
  Discord. By default: approvals and alerts.
- **Retention:** 90 days, as the event store keeps them.
- **A `notify` from a conversation that read outside content** is marked visibly on every surface. It does not ask first.

What the owner did not decide, and what changes it:

- The length and form of a notification's text. The model writes it, so a cap and a gist-only rule are to be designed.
- The names of the phone and island targets (by token name, or a new client kind).
- The categories an island (desktop) app receives. Its token was not read.

Corrections and additions:

- No new tool: `notify` already takes targets, and it is extended, not replaced.
- Targets today are `web`, `cli`, `console`, `discord` and `script`. The phone and the island are both `script` tokens, so they cannot be
  targeted separately.
- `notify` is in neither `RAISED_WHEN_TAINTED` nor `OUTSIDE` (`gate/actions.py`). A run that read a hostile mail could push text to the
  phone or to Discord without asking. The visible mark is the mitigation the owner chose.
- A mail's body never leaves the machine through a notification; only the text the model wrote about it does.

Left for the implementation (the owner asked to see a proposal before it is built):

- The Discord categories and their defaults; the phone's type list and its default ticks; the tab's layout on the web and on the phone.
- The read-state table (the next migration number, checked against the worktrees when it is written).
- The change of the phone app, in the `clara-companion` repository: the tab, the type ticks, and reading `category` from the event instead of mapping
  it by hand.

What the current design already sets:

- `docs/DECISIONS.md` (« Discord layout ») gives each category its default channel; changing the defaults is a recorded decision to
  replace, and the choice per category stays.
- `docs/DECISIONS.md` (« alerts cannot be switched off ») keeps alerts on `#alerts`.
- `FEATURES.md` must name every new setting, surface and tool, and the tool count is checked by `tests/test_docs.py`.
- Each client's cursor moves on acknowledgement (`events/store.py`, `listen`); the web acknowledges after each toast. A toast-free tab
  needs a new read path, not a change to the cursor for the other clients.
- The phone and the island acknowledge nothing yet (« Save, then tell », `clara-companion`), so the phone's replay is still open.
- This item depends on « Live answers from every client », which covers the automation answers shown live on the web.
