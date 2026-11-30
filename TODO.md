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
in the separate `clara_coucou` repository; this item covers the Clara side.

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
- `coucou_copy/CLAUDE.md` (line 32): the phone's token is `phone`, created with `--approvals all`; a voice phrase must never approve.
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

## Permission tags stay on a tool call after the answer

A tool call that waits for your permission shows an « asked permission » tag on its line, and the sub-agent card shows the same
state. The tag is read from the text stored in the call's result (`web/src/lib/tools.ts`, `outcome()`), which the server writes
when the call is held (`gate/approvals.py`, `WAITING`). When the request is settled, `finish()` updates only the approvals table:
the stored message is never rewritten, so the tag stays after you approve or refuse. A refused request also stores an empty result,
so it stays on « asked permission » instead of saying « refused ».

What the owner decided:

- **After the answer:** the tag shows the real outcome. After a yes, the tool's real result (done or failed). After a no, « refused »
  on the tool's name. « asked permission » goes away once the request is answered.
- **Scope:** every conversation, the main chat and the sub-agent conversations, since they share the same card.
- **Expired request:** a request that ends with no answer shows « not run ».

What I corrected or added to the owner's plan:

- **Refusal:** a refused call must say « refused », not « asked permission ». The text the server writes for a refusal is not stored
  with the call, so the card cannot read it today.
- **The stored result stays as it is:** it is also what Clara reads on her next turn, so rewriting it at the answer would change her
  context. The fix shows the answer without rewriting history.

Not decided:

- Nothing for the owner to decide here.

Left for the implementation (the owner asked to be shown a proposal and to approve it before it is built):

- Where the card gets the answer: a lookup of the request's status in the approvals table, using the request number in the stored
  text (the suggested way), or the live approval events in the page. Plus a test.

What the current design already sets:

- `docs/DECISIONS.md` (the row on the « refused, failed, not run or waits for permission » tag) reads the state from the stored words,
  « which are what is stored ». The fix keeps that for old conversations, or changes that row.
- The approvals table keeps each request's outcome (`done`, `failed`, `denied`, `expired`) and its result.
- Code: `web/src/lib/tools.ts` (`outcome()`), `src/clara/gate/approvals.py` (`WAITING`, `DENIED`, `finish()`).
- Read in the code only; the bug was not reproduced in a browser.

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

Small (hours; about one file and a test each):

- The quick half of API-1: scope `all` on the writes of `api/admin.py` and `api/models.py`, and on the console's `/tokens`,
  `/secrets`, `/stop`, `/restart`, `/update`.
- Delete `src/clara/triggers/` (only `__pycache__`, not tracked); rebuild the vulture launcher (it points to a removed
  `~/clara-rebuild`); remove the dead code of AGT-21, API-30, AUT-17, PAK-33, SEC-22.
- Move `connectors/forms.py`, `quizzes.py` and `asks.py` (the `qcm` and `ask_questions` stores) out of `connectors/`.
- One test per twin table, on the pattern of the shortcut twins: the approval answers of the server and the island, the mirror's
  `LABELS` and the web's `NOTES` against the toolbox, the client names against `auth/tokens.py::CLIENTS`.

Medium (days; several modules):

- Declared authorization (above), deciding on the token's kind rather than the `X-Clara-Client` header (API-2).
- One helper to move slow work off the event loop (attachments, HTML and PDF, vault walks, size walks), and RE2 for every regex a
  model or a stranger supplies (theme 4).
- The whole text in the approval: the server keeps the whole summary for `run_network` and the other outbound classes; a client
  that cannot show it whole disables Allow and points to the web site, as the phone already does.
- Real types for the 17 `Any` fields of `Services`, then mypy in CI on a growing list of packages.
- One shared helper each for the HTTP client with retry (DUP-6, CON-31), HTML to text (CON-6), the JSON object in a model's answer
  (DUP-2), path normalising (DUP-4) and the one-line cut (DUP-3).
- Save, then tell: a notification is written in the same transaction as the state; the event cursor is acknowledged after delivery
  (AUT-5, CON-13, OPS-10 / CTR-4).
- Split the four largest files, each keeping its public face: `agent/turn.py`, `automations/service.py`, `web/src/pages/Chat.svelte`,
  `src/clara_discord/bot.py`.

Large (weeks; a design first):

- An enforced import direction: core (`db`, `timeutil`, `secrets`, `auth`) → `gate` and `tools` → `memory`, `llm`, `agent` → the
  optional parts → `api`, `cli`, `ops`. It needs pack lookups passed into `gate`, the mirror's clock reached through a hook, and
  `SourceEvent` in a neutral module so `connectors` and `automations` stop importing each other.
- One API contract for the web, the island and the phone.
- A pack declares its tools whole (tool objects, labels, notes), served by `/v1/packs`; the mirror and the web read them from there.
- Taint carried by the data (rows, files, facts) instead of the turn.

What I corrected or added to the owner's plan:

- **Declared does not mean closed.** DECISIONS keeps some writes open to any token (dictating and asking for a new dictation
  conversation, `fire` on a source that is not trusted), and the chat, reminders and tasks are open to any token too. They stay open
  by being declared so; no recorded decision is reversed.
- **The routes the Discord bot calls must be declared for it.** The bot has a `safe` token and calls `POST /v1/clients/heartbeat`
  and `/v1/discord/report|event`; left undeclared, the closed default would break it.
- **The API contract crosses into `coucou`.** This item covers the server side (publishing the schema or a shared fixture); the
  island and phone types are built in that repository.
- **Taint on the data comes last.** It is the largest change (agent, memory, workspace, automations); whether it is still needed is
  checked again once the taint fixes of « Fix first » are in.
- **The single SQLite connection stays as it is.** OPS-4 and PAK-5 are fixed where they are.

Not decided:

- Which approval scope the connections writes need (open to every token today, with no recorded reason).
- The order of the medium changes.
- Whether the island and phone types are generated from the OpenAPI schema or read from one shared fixture file.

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

## Web site: loading time

The owner asked for the web site to load faster. Its start-up bundle is one JavaScript file of about 800 KB (minified, not
compressed), plus 109 KB of CSS, and KaTeX is loaded at start from `web/src/main.ts`. A first pass was merged on 2026-11-01
(commit `885c2c5`: retries, status off the event loop). The wait is felt when opening a long conversation and when switching pages.

What the owner decided:

- **Where the wait is:** opening a long conversation, and switching pages (Settings, Library, Admin).

What I corrected or added to the owner's plan:

- **Measure before any design:** the cause is not known. Both screens are timed in a real browser first, and the numbers are kept in
  this item.
- **What is left of the first pass:** this item starts from what the merged pass did not change.

Not decided:

- The target: how fast is fast enough, in seconds or as a score.

Left for the implementation (the owner asked to be shown a proposal and to approve it before it is built):

- How the bundle and KaTeX are split, the data requests of each page, and the tests.

What the current design already sets:

- A long conversation is already windowed (`Chat.svelte`, `range`, `padTop`, `padBottom`).
- The bundle is built into `src/clara/web/dist/` (checked on 2026-11-29).

## Web site: notifications

The web site shows notices as toasts and an alert count. They are easy to miss or to misread, and nothing reaches the owner when the
tab is hidden.

What the owner decided:

- **Too many:** several notifications of the same kind are grouped into one line with a count.
- **Not seen when the tab is hidden:** a browser notification, switched on from a switch in Settings or the account tab.
- **Unclear:** the wording is made exact, and each notification opens the thing it is about.

What I corrected or added to the owner's plan:

- **The browser path already exists but never asks:** `web/src/lib/live.ts` sends a browser notification when the tab is hidden and
  permission is granted, but nothing calls `requestPermission`. This item adds the switch, not a second path.
- **The permission is asked from a click:** browsers generally block a prompt that is not made by a click. Not checked in a browser;
  to verify when built.
- **Secure context:** the Notification API needs HTTPS, and the site is reached over an HTTPS tailnet address
  (`docs/OPERATIONS.md`). Not tested.

Not decided:

- Which kinds of notification are grouped together.
- A history of notifications: not chosen, so not in this item.

Left for the implementation (the owner asked to be shown a proposal and to approve it before it is built):

- The design of the grouped line, the place of the switch, and the wording of each notification.

What the current design already sets:

- Toasts last 4 s (8 s for an error) and wait while you point at them (`FEATURES.md`).
- The server's « save, then tell » is in « The code's structure: what to change »; this item does not touch it.

## Web site: model action readability

Clara's tool calls show as run lines that open to their arguments and results. A long run takes too much space, and the arguments and
results are raw data.

What the owner decided:

- **Too many lines for one answer:** a long run of tool calls takes too much space.
- **Raw data:** arguments and results are shown as they come, not in a readable form for each tool.

What I corrected or added to the owner's plan:

- Readability is partly built (`FEATURES.md`, « Web site readability »: sizes and contrast). This item does not change those.
- It shares `Chat.svelte` with the split in « The code's structure: what to change »: it is built after that split, or rebased on it.

Not decided:

- The state marks (`refused`, `failed`, `waiting`): not chosen as a problem, so not in this item.

Left for the implementation (the owner asked to be shown a proposal and to approve it before it is built):

- The summary form of a run, the readable form for each tool, and the tests.

What the current design already sets:

- A run of calls is one line that opens to each call's arguments and result (`FEATURES.md`).

## Web site: UI/UX feedback

Four places where the site gives no signal that something happened.

What the owner decided:

- Clara is working but shows nothing.
- A save or an action finishes with no visible result.
- An error says too little.
- A button is pressed and nothing changes yet.

What I corrected or added to the owner's plan:

- The first point overlaps « model action readability »; the boundary between the two is set when they are built, so that neither
  repeats the other.
- `aria-busy` on a button already exists as a state (`docs/WEB-DESIGN.md`, rule 3); the last point extends it to every action.

Not decided:

- Which actions get a confirmation text.
- The rule for the wording of an error.

Left for the implementation (the owner asked to be shown a proposal and to approve it before it is built):

- The form of each signal and where it appears.

What the current design already sets:

- Errors are `role="alert"` toasts from `toast(text, kind)` in `web/src/lib/state.svelte.ts` (`docs/WEB-DESIGN.md`).

## Web site: colour palette

The colours are the « Cyanotype » design, recorded by the owner as the first decision of `docs/DECISIONS.md` (line 17).

What the owner decided:

- Nothing yet: the owner left it open.

What I corrected or added to the owner's plan:

- Replacing Cyanotype reverses that recorded decision: the item must say so and record the new one. Refining its values reverses
  nothing.
- A new colour needs a light and a dark side and a contrast check (`docs/WEB-DESIGN.md`).

Not decided:

- Whether the palette is refined or replaced.
- What it must improve: contrast, the look, or both.

Left for the implementation (the owner asked to be shown a proposal and to approve it before it is built):

- The values, and the tokens they change.

What the current design already sets:

- Every colour is a token written once as `light-dark()` (`docs/WEB-DESIGN.md`); no literal colour is written outside the token block.

## Clara loads the tool packs herself

The owner asked to replace the choice of tool packs by a tool with which Clara loads a pack: the pack's tools become available to her.
Today the « + » menu switches packs on per conversation, and a pack's tools are offered only while it is on (`src/clara/packs/registry.py`,
`Packs.hidden`; `Packs.with_mode` adds a mode's packs without taking any away). The aim is easier management of the tools: Clara does it
herself. The owner set aside token saving as an argument: measured, the packs' schemas weigh about 290 to 1,460 tokens each, and a catalogue
of the packs in the prompt would cost about 500 tokens a turn.

What the owner decided:

- **Clara loads only the packs her mode allows** (its list of packs, as the mode is now). A pack she loads grants no permission: the verdicts of
  the mode still decide each call.
- **Loading asks nothing**, not even after outside content has been read: the mode decides. The tool's `(if tainted)` verdict is `approve`.
- **A loaded pack stays on for the conversation until it is removed.** Clara can load and remove a pack.
- **The « + » menu stays**, to see what is on and to switch a pack off.
- **Chats only:** an automation's run and a sub agent do not have the tool.
- **The approval card of `skill_pack` stays** for skills (`docs/DECISIONS.md`, 2026-11-14); this item does not change it.

What I corrected or added to the owner's plan:

- **The check happens at the call, not only in the offer.** The tool refuses a pack outside the mode's list when it is called, as well as
  hiding it. `Toolbox.call` already refuses a tool that was not offered; the rule is written here so that it is not left to that alone.
- **A loaded pack is offered from the next round**, as `skill_pack` and `vault_opener` already do (`src/clara/agent/turn.py`, around line 932).
- **`approve` when tainted is safe only because loading grants no right.** Any later change of this rule must keep that reason, and the
  tools of the loaded pack keep their own verdicts.
- **It shares the registry with the item « The code's structure: what to change ».** That item moves pack lookups into `gate`; this one edits
  the same registry, so the two should be ordered or the second one rebased on the first.

Not decided:

- Whether Clara's reply shows a line when she loads or removes a pack (proposed: yes, so the owner sees what changed).
- The effect of a change of tool list on the provider's prompt cache. Not verified: `docs/PROVIDERS.md` says nothing about it. Check it
  before the design is approved, since it decides whether an unexpected load costs more than it saves.
- The names of the tools, of the gate classes and of their line in the default mode file: left for the implementation.

What the current design already sets:

- A pack grants no permission (`docs/DECISIONS.md`, « Special tools: what a pack is »); a mode's lines about a pack's tools count only while the
  pack is ticked in that mode (2026-11-22).
- A mode's packs are added to a conversation's, never taken away (`Packs.with_mode`).
- A gate class with no line in the default mode file takes the built-in line (`docs/DECISIONS.md`, the default mode file row), so the new
  classes need an explicit line in the shipped file.
- `FEATURES.md` must name every new tool, and the tool count line must be updated (`tests/test_docs.py`).

## Background work: Clara resumes when a sub agent or an approval ends

Today `delegate` waits for the report of its sub agent, so one answer that starts several sub agents waits for all of them. A chat
waits 10 minutes for an approval, then goes on without the action; a late answer runs it and starts a short follow-up turn
(`docs/DECISIONS.md`, 2026-11-26, and the row on the 10-minute wait). This item makes sub agents and approvals background work: the call
that starts one returns at once, and the server resumes Clara in the same turn when it ends. What the owner sees does not change: the
approval card, the side panel of sub agents, and the messages the owner writes during a wait.

What the owner decided:

- **Starting a sub agent:** `delegate` returns at once (« started, id X »). The sub agent runs in the background, and Clara can start
  another as soon as a place is free (`sub_agents_max`, 5 at most per conversation).
- **Resuming:** when a sub agent ends or an approval is answered, the server resumes Clara in the same turn. There is no `wait` tool:
  the resume is automatic.
- **While she waits:** a status line says what she waits for (« Clara waits for sub agent « … » (2 of 3), approval #12 »). The approval
  card and the sub agents' side panel stay as they are.
- **Hidden from the conversation:** the report of a sub agent and the result of an approval are not shown as a message of the owner's.
  Clara receives them as the context of the resume.
- **Remembered:** what was hidden stays in what Clara reads on her next turns (for example « approval #12 was refused »).
- **An approval not answered:** the turn waits one hour, then gives up waiting with « still waiting » (what it says today). The request
  stays valid 24 hours.
- **Scheduled tasks:** an automation's or a reminder's run starts its sub agents in the background and resumes the same way as in a chat.
- **Discord:** no status line. Approvals stay in `#approval`; sub agents stay out of the Discord mirror.
- **Decisions replaced:** this replaces « `delegate` waits for its report » (`docs/DECISIONS.md`, 2026-11-26) and the 10-minute wait for
  an approval (`docs/DECISIONS.md`, the row on the 10-minute wait). Those rows and the sections « Sub agents » and « A message while she
  waits » of `FEATURES.md` change when the item is built.

What I corrected or added to the owner's plan:

- **One resume for two sources.** Sub agents and approvals share one way to resume, not two.
- **Hidden does not mean clean.** A hidden report still taints its parent, as a shown one does (`taints=True`). Hiding it from the
  conversation does not lift the rule.
- **Same stored result as the approval tags.** This item and « Permission tags stay on a tool call after the answer » both change what
  is stored for a held call. The tag fix comes first, or the two are done together.
- **« Hidden » needs a marker in storage.** The stored entry must say it is not shown. This may need a migration; its number is taken at
  merge (`main/CLAUDE.md`).

Not decided:

- The ceiling of a sub agent's wait: none, or a duration?
- A restart: the work in progress is marked failed, as today (`recover()`, `src/clara/agent/subagents.py:148`). This is a proposal, to
  confirm.
- A conversation that waits holds its lock, so a scheduled task aimed at the same conversation waits too. Is that acceptable?
- One model call per sub agent that ends, or ends grouped together?

Left for the implementation (the owner asked to be shown a proposal and to approve it before it is built):

- How the status line shows many items at once, and where the hidden entries are stored.
- The tests: the fixtures set `CLARA_APPROVAL_WAIT=2`, and some tests assume the 10-minute wait.

What the current design already sets:

- A report taints its parent for good (`taints=True`, `docs/DECISIONS.md`, 2026-11-26).
- A sub agent stops with its parent (`src/clara/agent/subagents.py:297-298`).
- Sub agents use the background pool (`CLARA_BACKGROUND_SLOTS`, `FEATURES.md`): background work shares that pool.
- An approval stays valid 24 hours, and a late answer runs the action and starts a follow-up turn (`docs/DECISIONS.md`, the row on the
  10-minute wait).
- A message the owner writes during a wait is read and answered (`FEATURES.md`, « A message while she waits »): nothing changes there.
- Migration numbers are taken at merge (`main/CLAUDE.md`).
