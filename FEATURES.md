# Clara 1.0: features

This is the precise list of what Clara 1.0 does: every client, tool, mode default, route, setting, alert and limit.
`tests/test_docs.py` checks it against the code: a tool, a route, a setting, a console command, a secret, a runtime
setting, an event kind or an alert the code has and this file does not name makes the test suite fail.

What Clara deliberately does **not** do is in [docs/NON-GOALS.md](docs/NON-GOALS.md).

Contents: [1. Who it is for](#1-who-it-is-for) · [2. Clients](#2-clients) · [3. Conversations](#3-conversations) ·
[4. Memory](#4-memory) · [5. Time](#5-time) · [6. Knowledge](#6-knowledge) · [7. Workspace and scripts](#7-workspace-and-scripts) ·
[8. The outside world](#8-the-outside-world) · [9. The gate and the modes](#9-the-gate-and-the-modes) · [10. Tools](#10-tools) ·
[11. Models](#11-models) · [12. Security](#12-security) · [13. Operations](#13-operations) ·
[14. Settings](#14-settings) · [15. HTTP API](#15-http-api) · [16. Limits](#16-limits)

---

## 1. Who it is for

One person, on one Linux machine, reachable only from that person's own devices over Tailscale (one door for events from
the internet exists when you turn it on: *Event sources*, « The events door »). There are no
accounts, users, passwords, roles, credits or quotas: every client token has the same power, and every conversation,
fact, task and file belongs to the same person. Clara is an agent: she remembers, keeps time, reads and writes files
in her own workspace, runs scripts in isolated containers, and reaches GitHub, Google Drive and the web, each action
going through the modes you set.

## 2. Clients

All clients speak the same HTTP API (section 15) with their own token, and share one list of conversations.

| Client | What it is | Token client |
| --- | --- | --- |
| Web site | Svelte single-page site served by Clara itself | `web` |
| `clara-chat` | Terminal chat | `cli` |
| `clara-admin` | Terminal admin console (the console commands below) | `console` |
| `clara-discord` | Discord bot in your private server, answers your user id only: its conversations are threads in forums, `#general` says what is pending (separate process) | `discord` |
| Desktop island | A Windows app (Tauri, a separate repository: `clara-companion`): a small island at the top of the screen with her status, the requests and questions waiting for you, a quick chat and notices; a private build | `script`, `approvals: all` |
| Phone app | The same for Android (in the same repository): the polls, the chat, the requests and questions, notices; a private build | `script`, `approvals: all` |
| Your scripts | The HTTP API and its event stream | `script` |

### Web site

Sign in once by pasting a `web` token (a token of another kind is refused with 403); the browser keeps an HttpOnly, Secure, SameSite=Strict cookie (30 days idle,
90 days at most) and sends the `X-Clara-Web: 1` header with every call.

The design is the first Clara site's ("Cyanotype"): a Prussian-blue navigation rail in both themes with Clara's
portrait, the page in cool chalk (or deep blue in the dark theme), one violet signal for what is live or waits for you,
Hanken Grotesk and Epilogue served by Clara herself (SIL Open Font Licence, the licences at `/fonts/`), line icons.
The rail holds **New chat** (the logo leads to the same place: the chat has no link of its own), the pages you work in (Projects, Tasks & reminders, Automation, Library),
the list of conversations (on every page) and **Settings**, whose eight pages share a tab bar (Memory, Connections, Modes
& approvals, Skills, Dictation, Models, Usage, Admin). The logo and **New chat** stay at the top, the account tab at the foot; the pages and
conversations scroll between them. The connection is a lamp on Clara's portrait: green when connected, amber while
it reconnects, red when Clara is not reachable. Pinned at the foot: **Waiting for you** with a count when approval
requests wait (it opens the Waiting tab of the Modes page), and the account tab, which shows the name of the token you are signed in
with and a red count while alerts are active (also on the Admin tab). It opens onto **Settings**, an **Auto /
Light / Dark** theme switch (remembered in this browser, applied before the page is drawn) and Sign out. On a phone
the rail, with the list of conversations, slides in over the page (focus moves into it, and the page behind is inert until
it closes; a conversation's pin, rename and delete are one ⋯ button there, as there is no hover). Checkboxes are drawn in the site's style (a box that fills violet, with a white tick). A question that needs an answer (delete, revoke, a secret's value, when a token or an account is attached)
opens a dialog in the site's own style: Escape cancels, and a secret is typed in a masked field. Notifications wait while
you point at them and can be dismissed (an error stays 8 seconds; on a phone they sit at the top of the screen, so that they never cover the box you write in). The first Tab stop is **Skip to content**. Pages:

| Page | What you do there |
| --- | --- |
| Chat | Streamed answers with thinking, Clara's portrait beside each answer, tool calls in the order she made them (a run of calls is one line that opens on each call's arguments and result; a call that was refused, failed, was not run or is waiting for your permission says so on its line, before it is opened, with a `refused`, `failed`, `not run` or `asked permission` tag and the tool's own name in place of what it would have done, and a run counts them beside its summary; once its request is answered, a call that asked shows how it ended instead of `asked permission` (no tag and the tool's real result when it was done, `failed`, `refused`, or `not run` when nobody answered in time), at once and in old conversations, while the stored result Clara reads is not rewritten; a reader's `WARNING:` line is shown under the result, outside the part that scrolls, so a long result never hides it), Markdown with LaTeX (KaTeX) and code; the **"+" menu** of the box you write in (add files, switch special tools and web search on or off, the second brain, choose the project; the choices are saved with the conversation), the **mode** selector beside it (the mode of the conversation, or « Follows the project / the default mode » when it has none of its own; a new conversation can be started in a mode; in a chat or a sub agent's conversation, a mode's packs are the ones Clara may load herself, and choosing one switches none on) and drag and drop for files (PDF, Word, text, pictures, animations); a **`/` menu** when the text of the box starts with a slash (see *Skills*), a skill command drawn in the history as you typed it, and a skill Clara ran herself (`skill_run`) drawn as a run line, « Ran the skill NAME » (its arguments are on the opened call), with no bubble for the instructions she was given; approval requests inline (a question of `ask` that carries an action shows Clara's message under « Clara wrote: », a folded **What will run: <tool>** with the gate's summary, the arguments, the reason and a « read outside content » mark after a tainted turn, and **Refuse** and **Yes, run it**; refused, dismissed, withdrawn or expired, a short line stays under the call) (a request with several lines, such as « Arguments: … » under « Run the skill NAME. », keeps its line breaks); the **side panel** on the right of a conversation (a button in its header, with a count; closed until something arrives, it opens by itself on the first card unless you closed it, and on a QCM when Clara makes one; your choice is kept in the browser; a drawer on a phone): one **card** for each workspace file Clara wrote in the conversation (name, folder, when it was first written, **Download**), for each vault note she created or edited in it (name, Created or Edited, folder, when, size) and for each QCM (title, questions, how far you are). When the conversation has a plan (pack **Plan**, section 5), its **Plan card** comes first, read only (no button changes it: you steer it by writing to Clara): the title, a progress line (« 3 of 4 done · 1 dropped »; a dropped step is out of the count, and once no step is left to do « All steps done »), and the numbered steps, each with a status mark of its own shape (ring: to do, half disc: in progress, tick: done, cross and struck through: dropped; a screen reader hears the word), its note, and a visible « Written after outside content » tag on a step Clara wrote after reading a mail or a page. The card counts as one in the button, it opens the panel by itself the first time it appears (unless you closed it), it is read again when a conversation is opened, including an automation's from its history, follows the `plan` events live, and disappears when Clara removes the plan. When Clara has started **sub agents** (`delegate`, section 3), a **Sub agents** section follows it, newest first: one card for each, with its title, a state badge (*Running*, *Done*, *Asked* when it ended with a question for Clara, *Failed*, and *Asks you* while one of its own requests waits for your permission), a muted line (« Reported 2 minutes ago · 1 file written », or « Waiting for your permission: … » with the request) and **Open its conversation**; the whole card is a link to `#/chat/<its id>`. The cards count in the button and open the panel by themselves the first time (unless you closed it); they are read again (`GET /v1/conversations/{conversation_id}/sub-agents`) when the conversation opens, when a `delegate` call starts, when what her answer waits for changes (a sub agent that reports leaves the `waiting` line), at the end of an answer and when an approval is answered. **Each section folds** by its title (a button with `aria-expanded`): **Sub agents**, and **Made here**, which holds the files, notes and quizzes and shows its title with its first card; the plan card does not fold. A folded title shows how many cards the section holds (« Sub agents · 2 »), and « 1 asks you » when a sub agent has a request waiting for your permission (the approval itself stays in the chat); a new card (a file, a note, a quiz, a sub agent) opens a folded section again. Every section starts unfolded, the choice is kept in the browser, one for each section and not for each conversation, and the drawer on a phone folds the same way; folding changes nothing Clara reads. **A sub agent's conversation** is the same page as any conversation, reached from its card (it is not in the history): a **Parent conversation** link in its header (**Parent** on a phone; `parent` on the conversation), a box that writes to it, and the "+" menu (special tools), the **mode** selector and the model selector, all editable as in any conversation. A click on a file or a note leads to the **Library** and opens it there (`#/library?path=…` for a file, `#/library?view=vault&note=…` for a note): the Library is the whole workspace and the whole vault. A QCM card replaces the list with the quiz, one question at a time as in NotebookLM: a progress bar and arrows, lettered options, **Hint**, **Check** (right and wrong are coloured at once from Clara's key and her correction follows in the chat), **Skip** (Clara is not woken), the explanation, and at the end a score with each question's result and **Retry**; answers wait in a queue while Clara is still correcting the one before. The chat keeps a chip where the QCM was made. `ask` with questions shows them (under « Clara wrote: » and her message, when there is one) above the box you write in, one after the other (keys 1 to 4, a last "Other" line where you write anything, **Back**, a review step before **Submit**, Escape dismisses them, except in the box you write in); **while her answer waits** (for a sub agent's report, an approval card or those questions: the `wait` event) the box stays open and **Send** appears beside **Stop**, the box says « Clara is waiting: write to her », a line above it says what her answer waits for (« Clara waits for: sub agent « Library hours » (2 of 3) · approval #12 », the first three, then « +N more »: the `waiting` event), your message is sent at once (`POST /v1/conversations/{conversation_id}/run/messages`, text only) and drawn at once with the note « Written during a wait: Clara reads it at the wait point. » (« Read at the wait point. » once she has), and her answer is a reply of its own after it; a call that waits (`ask`) ends in the reply before, and a card she asks again shows once, below her answer; if she is no longer waiting the message goes back in the box (section 3, *A message while she waits*), and outside a wait the box has no Send while she answers, as before; edit a message or ask again (versions, with arrows between them); a reply that failed or was cut off has **Try again** (its question is asked again, as a new version when it is stored); the question is stored when it is sent, so a stop or an error before the first word leaves it on screen with `[This answer was interrupted: …]` and **Try again**, also after a reload, and the conversation list shows the conversation as soon as the answer starts; stop an answer (it goes on if you leave the conversation or close the page: open it again and you see what it did and the rest as it comes); pick the model per conversation; start an **incognito** or a **local-only** conversation; compact it; a click on **N % of the context** in the header opens **what fills the context of the last reply** (a popover, a bottom sheet on a phone; Escape or a click outside closes it): five rows, **Instructions**, **Tools**, **Skills**, **Summary** and **Messages and tool results** (Clara's reply included), each « about N » tokens, the five adding up to the total the badge counts; Tools and Skills show how many and open on their names (never the text of an instruction or a skill); it says it is that reply's prompt and not the whole conversation, names that reply's model and window, and says so when the model changed since; the Summary row has a **Summarise** button; a conversation with no reply since this was added says the split is not available until the next one (`context.breakdown` of `GET /v1/conversations/{conversation_id}`, stored when a reply ends and kept until the next one, a summary made since included); an **Outside content** tag in the header (**Outside** on a phone), beside Incognito and Local only, when the conversation read outside content (a page, a mail, a file from outside): `tainted` on `GET /v1/conversations/{conversation_id}` says what the next turn starts with, the conversation's whole path counted as the gate counts it, and the page reads it again at the end of each answer. It is a button: a hover shows its sentence («Anything that writes outside Clara asks first»; with the verdicts of the conversation's mode it can say more), a click, or a tap on a phone, writes the same sentence under the header. The page does not read the conversation's mode here, so it says what the default mode does: that writes ask; a note or file she writes leaves no card in the chat by itself (the run line says what she wrote, and the side panel lists it); files sent in a conversation are downloaded through the API; a file she **presents** (`present`) is a card at the end of her answer: its name, folder and size, a « from outside » tag when a workspace file came from a mail attachment or a script's network output and you have not trusted it, **See in the workspace** (the Library, `#/library?path=…`) and **Download**; for a vault note **See in the vault** (`#/library?view=vault&note=…`) and **Download** (its text); for a Google Drive file its name and **Open in Drive**, which opens a new tab on Google. The card is found again from the stored conversation when you open it later (`presented` on the messages of `GET /v1/conversations/{conversation_id}/messages`; a Drive file's name comes from what is kept here, never from a call to Drive), follows an answer that is edited, tried again or switched to another version, and shows « No longer in the workspace » (or the vault) if the file was deleted since. It is not in the side panel (which already lists the files she wrote) |
| Chat → goals | A message that starts with `/goal` (the word alone, then a space or the end) is sent to `POST /v1/conversations/{id}/goal` and never to the model, in a conversation that exists or one about to start (it is made first, except for a bare `/goal`, `clear` or `resume` there, which answer with a note and make nothing). `/goal` is a row of the `/` menu (see *On the web site* under *Skills*): the box draws its name in the accent colour, and once the name is followed by one space the syntax shows after it as faded text, `[--turns N] [--minutes N] [--model provider:model] <condition> \| clear \| resume`, until you type a letter. What the server answers is drawn as a small italic note across the conversation (it is not stored, so a reload leaves it out). When it says the goal is running, the page follows `GET .../run` and **one line above the box** shows the goal, read when the conversation opens and changed by `goal_turn`, `goal_state` and the answers to commands: while it works, a pulsing dot (still under reduced motion), *Goal · turn 3 of 10 · 4.2 of 15 min* and **Stop** (the same as the box's); paused, an amber line with the reason (*turn limit*, *time limit*, *waiting for your approval*, *stopped by you*, *server restarted*, a judge failure…) and **Resume**, which is hidden while an approval waits (the goal goes on after your answer, and the page follows it) and while a limit is reached, where **+5 turns** (turn limit) or **+10 min** (time limit) appear instead; green or red once the judge found it met or impossible, with its sentence and **Clear**. Under it the condition, on a line that unfolds when clicked. The followed stream has one `done` for each turn: the page draws each turn as its own reply and ends only when the stream closes, and a page reopened during a goal draws the stored turns, then the run's own. A message the server stored for a goal (« Goal: … », « Goal, turn 3 of 10 ») is a thin divider, never a bubble you wrote, and has no edit or ask-again button. The line is a polite live region, works in both themes and at 390 px, and every control is a button you can reach with the keyboard |
| Archive | Each conversation has an **Archive** button next to its Delete button (and in its row menu): an archived one is kept whole, can be read (Clara reads it with her tools as any other), and takes no new message, from the web, Discord or an automation's run (which then fails). The rail lists the archived ones under **Archived**; **Unarchive** brings one back. Archived in Discord, it is archived here, and the other way round |
| Conversations list | In the rail under the pages, on every page: one list shared by every client, searchable; pinned ones first, then the **projects** and the **automations** that are switched on, each a group that opens on its conversations (the latest 5, then "Show more"; open or closed is remembered in the browser), then the loose conversations, newest first; pin, rename, delete. A project or an automation shows its conversations here only when its **Show in history** button is on (all start off); a search looks through all of them, and a pinned conversation stays in Pinned whatever its group. A switch in the account menu, **Discord conversations** (on at first, kept in the browser), leaves out of the list what Discord started; a search and the pinned ones still show them. A conversation made by an automation's run belongs to that automation even when it has a project |
| Memory (Settings) | The global memory's facts: live, unconfirmed, expired, superseded, all; search; add, edit, pin, confirm, forget; source and dates shown. The memory of a project or an automation is on its own page |
| Tasks & reminders | Tasks with sub-tasks, due dates and reminders (list and calendar views); reminders to come; add and cancel; the **Booked calls** tab: the tool calls Clara booked to run later (what each does, when, and how it ended), with **Cancel** for one that still waits |
| Automation | One page for what Clara does by herself, unattended, with three tabs: **Automations** (what follows), **Event sources** (see *Event sources*; `#/automation?tab=sources` opens it) and **Feeds** (see *Feeds*; `#/automation?tab=feeds` opens it). One list (the name, the trigger in one line, the next time or the kinds of event, the last run and its status) and one form. **The form:** the name and what Clara does (**Run Clara** or **Only notify me**); **When: it starts a run when any of these happens**, a tree editor whose top is an Or of branches: **+ Event** (a kind of event, then a filter added field by field: a regular expression with the ticks *must not match* and *case-sensitive*, up to 5 conditions on a field with **+ condition**, a Yes/No control for a yes-or-no field), **+ Time** (*Once*: a date and time; *Window*: from, to, the weekdays; *Cron*, the advanced choice, with the engine's message on save) and **+ All of group** (one event with conditions of time, a window or a cron: a second event is refused on the spot, « An All of group holds at most one event: put two events in separate branches of the Or. »); the time zone; for a run, the **Mode** (see below), the project, the model, documents, *Local only*; the result (a short notice to every client, Discord included, **Show in history**, **Tell me when a run ends**); and an **Advanced** fold (if a time was missed, the answers offered follow the tree: *digest* needs an event; if the last run is not over; the pace; cleaning up). The editor is flat: a trigger saved with an Or inside an All of group, or a date inside one (from a chat or the API), is shown in words and kept as it is until you replace it. **Test** (a button on each automation) opens a dialog that tries the trigger on a stored event or on a moment and shows, node by node, whether it holds and why, whether a run would start, the message Clara would receive, the mode and its packs and whether the run is tainted. **Runs** lists its runs (events, status, what happened, skipped ones included); **Run now**, **Pause**/**Resume**, **Close it** and **Answer** for a run that waits. Each item has a **Mode** selector, the mode its runs have, which gives them their packs and their verdicts (empty: its project's, else the default mode; an automation has no tools or packs of its own: a body that sends them is refused with a 422). **The form has the same Mode field for a run** (a notification has no run, so no mode): the modes you made, « Follows the default » or « Follows its project or the default » first, with an **Edit the modes** link to the Modes page, a muted line « Packs of this mode: Mail, Plan » (or « none ») and a hint when the packs of the events the trigger waits for are not in the mode (« What this trigger waits for is read with the Mail pack: this mode does not list it »), worked out in the page from what is on the form, so it changes as you pick; it never blocks a save. The mode is set after the automation is saved (a separate call), so Cancel changes nothing. The **Test** dialog shows its mode and packs. There are no « Special tools » or « Tools of the run » fields any more. Each item also has a **Memory** button that opens the facts it keeps (the scope `automation:<id>`); deleting an item says how many facts go with it. An automation that waits for an event source that was revoked says so on its line and in its form (a *Source revoked* tag; its kind is listed as *(revoked)* in the event select, and the form asks you to choose another event or remove the branch before it saves). Clara can do the same from a chat when its **Automations** special tool is on (the "+" menu): each change she makes is an approval request you read first, with the trigger written in words, and the tool has no mode field, so she cannot give an automation a mode: it gets the default mode, or its project's |
| Projects | **New project** opens a stepped form like an automation's: *Basics* (name, description, instructions), *Content* (a card for each way to start: upload files, a folder, a GitHub repository, or start empty), *Tools* (a card for each special tool: the ones its new conversations start with) and *Review*; the project and its files are made when you confirm. On a project's page: upload files and archives, add a GitHub repository snapshot, sync or remove it, read files, set instructions, and the **Special tools** panel (a card per tool, **Save the tools**); the **Mode** of the conversations that follow the project; **Show in history** lists its conversations in the rail. Its card in the list says which tools beyond web search it starts with and how many facts it remembers (and how many wait for you). Its **Memory** panel is the same list of facts as the Memory page, for this project only: add, edit, pin, confirm (a fact Clara saved after reading outside content waits there, hidden from every conversation, until you confirm it) and forget; deleting the project says how many facts go with it |
| Library | One page for the files Clara keeps, with a switch at its top between its views: **Workspace** (the default) and **Vault** (`#/library?view=vault`). The old addresses `#/workspace` and `#/vault` still lead there. A link can name what to open: `#/library?path=notes/plan.md` opens that file in the Workspace view, `#/library?view=vault&note=Ideas/Kayak.md` that note in the Vault view (the chat's side panel uses them). Another place is one more view |
| Library → Workspace | File tree, read and edit files, upload, delete, git log with each commit's diff, undo, script runs and their logs (three small tabs: Files, History, Script runs). A file marked as coming from outside and not trusted is shown with its raw text and a note that says so (« This is the raw text of a file that came from outside. Clara reads it through a quarantined reader. ») |
| Library → Vault | Status of the Obsidian vault, search, read notes, sync, reindex |
| Connections (Settings) | GitHub token and the repositories Clara may use, with since when automations look at each (a repository that has a webhook source carries the tag « webhook: poll off »: GitHub calls Clara for it, so it is not polled); Google Drive consent (the Google address is shown before you confirm), a line that says Drive is the whole Drive, that Google ends the connection every 7 days while its app is in Testing, and « Connect Drive again: Clara now uses your whole Drive » when the connection was made with the old narrow permission (`old_scope` in `google` of `GET /v1/connections`); disconnect (the token is revoked at Google). A form that fails writes its error under it, tied to its field (`aria-invalid`), until you edit the field; a long account address in a heading is cut with an ellipsis (its full text is the tag's title); after **Connect** on Moodle or Auriga the focus goes to the section's sign-in button; the web client shows `lapses` (an ISO date) from the answer of `POST /v1/connections/auriga/finish`, in local time, in the « connected » toast and on the Auriga card, when the server sends it |
| Modes (Settings, `#/modes`; the old `#/rules` and `#/auto-mode` lead here) | One page with four tabs. **Modes**: a list (the default mode first, locked and marked *(file)*: it is a file the server reads, `CLARA_DEFAULT_MODE_FILE`, shown read-only, with a warning when the file is missing and the built-in copy applies; then the modes you made; **+ New mode**, which asks for a name of 30 characters at most and makes it empty, so that it follows the default for every tool; on a phone the list is a select) and, for the one opened, **Packs** (its packs as toggles: in a chat, the ones Clara may load; in an automation's run, switched on), a table with one row per tool under each of its action classes, for the tools it sets: a tool with no pack, or whose pack is ticked in this mode (the default mode shows all of them; **Normal turn** and **If tainted**, each *approve*, *ask* or *refuse*; the tainted one offers nothing more permissive than the normal one and follows it down when it is lowered), **exceptions per target** under a tool (`*@epita.fr`, `ws:private/**`, `domain:*.wikipedia.org`, added with **+ exception**, which starts at *ask*), a filter box, and **Delete mode** (a warning with how many conversations, automation conversations, automations, projects and, when there are some, dictation clients use it; they all move to the default mode; the numbers are sent back to confirm, `dictation_clients` only when there are some, and a 409 shows the new ones). A row the mode does not name is dimmed and says *from default*; changing it writes a line into the mode, and **Reset** removes that line. **Decided by the default mode** (not on the default mode's own page): a read-only table of the tools whose pack is off in this mode (tool, pack, and the default mode's verdict for a normal and a tainted turn); ticking the pack moves them to the table above and approves nothing. **Other lines** (a line over several tools or a class) stay editable, with the note *Ignored for: …* naming the tools of an unticked pack they cover. Only a token that may answer every request changes a mode; the others see them read-only. **Waiting**: the requests waiting (answer them; the tab and the rail show their count) and recent ones. **Test**: which line decides a call, for a mode, a situation, a tainted turn or a local-only conversation (`POST /v1/modes/test`). **Audit log** |
| Skills (Settings, `#/skills`) | The skills you hold, with **Add a skill**: the list shows each one's name and argument hint, its description, the special tools it needs as chips (by name), where it applies (*Everywhere*, or *N projects* with their names when they are few), its files and size, when it was added, and **Delete** (a question first). A line says « N of 30 skills ». **Add a skill** opens a panel with two ways, **Paste a SKILL.md** (and a name, for one whose frontmatter has none) or **Send a zip of the folder** (the browser reads the file; one over 1,400,000 bytes is refused before it is sent, in the server's words), and both go to **Preview** (`POST /v1/skills/preview`, which stores nothing): the name, description and argument hint, the packs it needs (one that does not exist is in the warning colour, « no such pack »), the warnings the server gives (`allowed-tools` ignored, fields left out, system files left out), a warning when it **replaces** the skill of the same name, **the text of SKILL.md** in a scrolling block, every other file (its path, size and note; a text file opens to show its text, up to 20,000 characters on screen; a binary one is only named), every problem that stops it (in the danger colour, announced), and **Where**: *Everywhere*, or *Only in these projects* (a choice among your projects, at least one, 50 at most). **Add the skill** is off while there is a problem or no project is chosen; a skill that would replace another asks first and then sends `replace: true`. Changing the text, the file or the name clears the preview, so that what is added is what you saw. Everything a skill holds is drawn as plain text. A token that may not answer every request sees the list with its controls off and one line saying why |
| Chat → dictation | A **microphone button** in the bar under the box (name *Start dictation*, then *Stop and send*; `aria-pressed`; 44 px on a phone): press it to record, a timer (mm:ss) shows in the button, press again to stop and send. **Cancel** (a button beside it) or **Escape** drops the recording. The microphone is opened by that press and by nothing else, and every track of the stream is stopped when the recording ends, so the browser's recording indicator goes off: on the second press, Cancel, Escape, at the longest dictation (`dictation_max_seconds`, read from the runtime settings, 300 if unreadable; the recording then stops and **is sent**), when the page is hidden or another conversation is opened (the recording is **dropped**, nothing is sent, and a message says so) and on an error. While the audio is turned into text the button is busy and Cancel aborts the request (the server then stops the work); a hidden page waits. The audio goes to `POST /v1/dictation?client=web` with `&conversation=` set to the open conversation; on a new chat with no conversation yet it is left out, the server uses or makes the web client's dictation conversation, and the page opens it. The recorder type is `audio/webm;codecs=opus`, else what `MediaRecorder.isTypeSupported` accepts (`audio/ogg`, `audio/mp4` on Safari). **Automatic sending off** (the default): the text is added to what is in the box (a space between, or after a line break as is) and the box is focused, with a note; you read it and send it. **On**: the page follows the run the server started as it follows a goal's (the question, the answer streaming, Stop, the goal line), and the list refreshes. Silence says *Nothing was heard* and puts nothing anywhere. The header of a conversation that took dictation shows a *Dictation* mark, next to the *Outside content* tag, whose note then says why (the conversation is tainted for good). Errors are toasts in plain words: refused microphone (and how to allow it), no microphone, microphone in use, *busy* (429: try again in a moment), the server's own sentence for 503 (`dictation_not_installed`, `model_not_installed`: how to fix it), too long, Clara already answering (409), timeout (504), no connection. **On a page that is not a secure context, or in a browser without `navigator.mediaDevices` or `MediaRecorder`, the button stays and explains itself when pressed** (Clara's https address and localhost are secure). A dictation is never an approval |
| Dictation (Settings, `#/dictation`) | The note first (speak, press, press; the audio is never kept; **automatic sending is an answer given in advance**; **a conversation that took dictation is outside content for good**, so what Clara writes outside there still asks; no spoken phrase approves anything; the site opens the microphone on a press only), then one block per client of `GET /v1/dictation/clients` (*This web site*, *Windows island*, *Phone*, *Terminal (clara-chat)*, *Discord*): **Send the text at once (automatic sending)**, the **mode** of its new dictation conversations (*Default mode* and the modes there are), its **tools** (the pack picker of a project, folded under a summary naming them), the conversation it dictates into now as a link (or *no conversation yet*), **Save** (one `PUT /v1/dictation/clients/{client}` with only what changed; off until something changes) and **New dictation conversation** (`POST .../conversation`; the rail refreshes). The server's refusal (a token that may not change them, a mode that is gone) is written under the block. A token that may not answer every request sees the controls off and one line saying why |
| Conversations list (dictation) | A small microphone, named *Dictation*, before the title of a conversation the list says `dictation: true` for |
| Models (Settings) | Providers (enable, check), the catalogue (show in pickers, set default, side-jobs model, fallbacks in order), a selector **Work with Clara / All / Don't work** that keeps the models Clara cannot use out of the way, each with its reason; the **Window** column gives each model's context window in tokens, with « (assumed) » after the number when it is only the provider's default (`131,072 (assumed)`) |
| Usage (Settings) | Token counts by day, model, kind, provider or client over 24 h to all time; the last calls |
| Admin (Settings) | Status, alerts, restart and stop; tokens (create, revoke); secrets (one panel per group, each with a link to the provider's page where its value is made: Ollama's keys page for `ollama_api_key`, and so on; set, replace or remove, values never shown; the refresh tokens are made by connecting, with a link to Connections); runtime settings (a value that is not JSON, or that is refused, is said in the dialog, which stays open on what was typed; a good save says so; **Sub agents at the same time** (`sub_agents_max`) has a number field of its own above the list, from 1 to 20, with its **Save** (disabled, with the message « Write a whole number from 1 to 20. », while the number is empty or out of range), and is not in the list below it: « Per conversation, from 1 to 20. A task sent to a sub agent that is working waits its turn. » The depth limit is fixed in the code and not shown); **Discord** (the bot's state and the channels it sees, which channel carries each kind of message, a test message per channel); debug switch; backups (list, back up now); releases (notes, install); the console |

The site is built at release time (`scripts/build-web.sh`): the machine needs no Node. Every page is served with a
strict Content-Security-Policy (scripts, styles, fonts and connections from the site only; nothing is inlined as a
`data:` URI, so KaTeX's fonts load too).

### `clara-chat`

`clara-chat [--url URL] [--token-file F] [--conversation ID | --resume] [--incognito] [--local-only] [--local-tools [--yes]] [message…]`

- With a message: one question, the answer, then exit. Without: an interactive chat with history and line editing.
- `--save-token` stores your token (typed hidden) in `~/.config/clara/token`, mode 0600.
- Reminders and notifications pop up while it runs; approval requests are answered at the prompt (o: allow once,
  r: refuse once).
- `--local-tools` gives Clara two client-side tools, `local_list` and `local_read`, limited to the folder you started
  in; each call is shown and needs your yes unless `--yes`. They run on your machine, not on the server (the
  client-side tools protocol: `tool_requests` events, then `POST /v1/turns/{turn_id}/tool-results`). A result taints the
  conversation for good, as other outside content does.

| Command | Does |
| --- | --- |
| `/new [incognito] [local]` | Start a new conversation |
| `/resume [id]` | List the terminal's conversations, or go on with one |
| `/conversations [words]` | Search every conversation |
| `/facts`, `/remember <text>`, `/forget <id>` | Memory |
| `/remind [daily\|weekly\|monthly] [@clients] <when> <text>` | A reminder (`+30m`, `+2h`, `+3d`, `09:30`, `tomorrow 09:30`, `2026-10-05 09:30`) |
| `/reminders`, `/unremind <id>` | Reminders to come; cancel one |
| `/tasks [all\|done]`, `/task <id>` | Tasks; one in full |
| `/task add [due <when>] [remind <when>]… <title> [\| <description>]`, `/task sub <id> …`, `/task done\|reopen\|delete <id>`, `/task move <id> <parent>\|none`, `/task set <id> title\|description\|due\|remind <value>` | Manage tasks |
| `/notify [@clients] <text>` | Send yourself a notification |
| `/model [provider:model \| default]` | This conversation's model |
| `/tools [<pack> [on\|off]]` | The special tools of this conversation: list them, or switch one |
| `/mode [<name>\|follow]` | The mode of this conversation: show it, or set it (a conversation not started yet is started in that mode); only a token that may answer every request can set one |
| `/approvals`, `/allow`, `/refuse <id>` | Approval requests |
| `/undo` | Revert Clara's last workspace change |
| `/skills` | The skills this conversation can run, one line each: `/name <argument hint>`, then the description (cut to the terminal's width); `/name arguments` runs one (see *Skills*) |
| `/dictate` | Speak into the microphone and put the transcript on the prompt line (or send it, see below) |
| `/quit` | Leave |

- **`/dictate`** records with an **external recorder**, started as an argv list (never a shell): `arecord` (package `alsa-utils`), else
  `parecord` (package `pulseaudio-utils`, which also works on PipeWire); no Python audio library is used, and with neither installed the
  command says so and names both. The recorder writes a 16 kHz mono WAV to its standard output, which is read into memory (no file); **Enter**
  stops it, and so does the maximum length (the server's `dictation_max_seconds`, read from `GET /v1/admin/settings` when the token may,
  else 300 s; also kept under what `dictation_max_bytes` allows). The recorder is killed on Enter, on the time limit, on Ctrl-C (which
  cancels the dictation) and on any error. The audio goes to `POST /v1/dictation?client=cli`, with `conversation=` the one open in the
  terminal, else the server's `cli` dictation conversation (which the terminal then opens). With the `cli` client's **automatic sending off**
  (the default) the transcript is put on the prompt line (where `readline` can prefill it; elsewhere it is shown and Enter alone sends it), to
  edit and send with Enter; **on**, the server has sent it and the terminal follows and prints the answer like any other. Silence says
  « Nothing heard ». The first `/dictate` of a session says that a dictated conversation is tainted for good. A transcript that starts with a
  slash loses it, so it is never read as a command, and nothing here answers an approval: they are answered by typing, as always. The
  setting is changed with `PUT /v1/dictation/clients/cli` by a token with approval scope `all`.
- A line `/name arguments` whose `name` is a skill of the conversation is sent as typed, and the server expands it. The skills are read
  once per project for the session (`GET /v1/skills?project=<id>|none`, the project of the conversation); a list that cannot be read
  only means no skill is offered. The terminal's own commands always win, and a word that is none of them gets the help.
- Where `readline` exists (not on Windows), Tab completes the first word of a line: the commands and the skills read at start and at
  each skill command. The history and the line editing come with it.

### Console commands (`clara-admin`, the Admin page's console, `POST /v1/admin/command`)

| Command | Does |
| --- | --- |
| `/status` | Version, state, models, storage, Tailscale, the events door (when it is on), backups, alerts |
| `/provider [list] \| enable\|disable\|check <id>` | Model providers; `enable` and `disable` need scope `all` |
| `/model [provider:model]` | Show or set the default model; setting needs scope `all` |
| `/models [refresh] \| show\|hide <ref>...` | The catalogue; `*` marks models shown in pickers; a model that does not work says why; `show` and `hide` need scope `all` |
| `/fallbacks [<ref>... \| clear]` | Models asked in turn when one fails; setting needs scope `all` |
| `/upkeep [<ref> \| none]` | The model of titles and summaries; setting needs scope `all` |
| `/tokens [list] \| create \| revoke \| approvals` | Client tokens (revoking works at once); everything but `list` needs scope `all` |
| `/secrets [list] \| set <name> <value> \| unset <name>` | The encrypted secrets store; everything but `list` needs scope `all` |
| `/school [status] \| disconnect <moodle\|auriga> \| forget-password` | Moodle and Auriga: who is connected, whether a sign-in lapsed, when the Auriga one lapses and whether a school password is kept (yes or no, never what it is), forget a site's token (Auriga's also forgets the password), or `forget-password`, which only a token that may answer every request can do. Signing in, and keeping the password, is the Connections page or `clara moodle connect`, `clara auriga connect` (the console never sets or shows the password) |
| `/automations [list] \| show \| add \| edit \| on \| off \| run \| del \| test \| runs \| events` | Automations: what Clara does when a trigger holds (a mail arrives, a time comes); `add <name> '<json>'` takes `when`, the trigger tree, and the other fields |
| `/sources [list] \| fire <source> [field=value ...]` | The event sources (programs that tell Clara something happened; made with `POST /v1/event-sources`): list them, or fire an event of one with your token |
| `/trust [list] \| <path> \| untrust <path>` | Workspace files that came from outside or were written after untrusted content: list them, trust one (Clara reads it as your own) or take it back; scope `all` only |
| `/mode [list] \| show <name\|default> \| conversation\|project\|automation <id> [<name>\|follow] \| new <name> [<pack,pack>] \| packs <name> <pack,pack> \| delete <name> [<conversations> <automation conversations> <automations> <projects>] \| verdict <name> <approve\|ask\|refuse> [tool=…] [class=…] [target=…] [tainted=<verdict>] \| unverdict <name> [tool=…] [class=…] [target=…] \| test <tool> <json> [mode=<name>] [tainted] \| import-legacy` | The modes: list them, show one (the default mode too), set the mode of a conversation, project or automation (or `follow`), make one, set its packs, delete one (the first call says how many conversations, automation conversations, automations and projects use it and the line to confirm with those numbers), set or remove a verdict line, test a call, or print a `default-mode.toml` made from the old levels and rules (`import-legacy`, see Operations); everything but `list`, `show` and `test` needs a token that may answer every request (scope `all`) |
| `/dictation [status] \| fetch-model` | Voice dictation: whether it is installed and the speech model fetched, or download the model (the only command or request that makes dictation use the network) |
| `/approvals [list] \| allow\|refuse <id>` | Pending approval requests |
| `/debug [on\|off]` | Full prompts and answers to the debug log for one hour; `on` and `off` need scope `all` |
| `/usage [24h\|7d\|30d\|90d\|365d\|all] [day\|model\|kind\|provider\|client]` | Token statistics |
| `/alerts [clear <key>]` | Active and recent alerts |
| `/audit [n]` | The last gate decisions |
| `/undo [commit]` | Revert the last workspace change (or a given commit) |
| `/vault [status\|sync\|reindex]` | The Obsidian vault |
| `/backup [now]` | Local backups (and the remote copy); `now` needs scope `all` |
| `/update [list \| <tag>]` | Tagged releases: list, or install one (preflight, then restart); installing needs scope `all` |
| `/restart [now]` | Stop and start again (the same release; scope `all` only) |
| `/stop [now]` | Graceful stop (`now`: cut running answers; scope `all` only) |

`clara-admin [--url URL] [--token-file F] [--save-token] [command…]`: interactive, or one command then exit.

### `clara-discord`

A separate process with its own Clara token (client `discord`) and its own Discord bot token, never in Clara's
database. It lives in a **private Discord server of your own** (you and the bot, nobody else) and uses four text
channels, each named by its id. It has **no direct-message function**: a DM to the bot gets no answer.

- **Start:** with `CLARA_DISCORD_AUTOSTART=true` the server starts the bot (`python -m clara_discord.bot`) when it
  starts, starts it again after a crash (2, 5, 15, 30, then 60 s apart), and stops it when it stops; it also expects
  its heartbeat (the `discord` alert). Otherwise run it as `clara-discord.service`. Use one of the two, never both.
- Connects with the guild, guild-message and message-content intents (the last is privileged: switch it on in the
  developer portal): no member list, no presences, no direct messages.
- Answers **only** `CLARA_DISCORD_USER_ID`, and only in its forums (the threads of the Discord mirror, below), in a thread of
  an automation's run under `#general`, and in `/` commands; every other user, channel and server is ignored without a reply. At start it finds the four channels: if one is missing, is not a text channel, or they are not all
  in one server, it refuses to start and says which. Only one bot runs per state file.
- **Conversations on Discord (the mirror).** Each place of the history is a **category** in your server with one forum
  in it: a project or an automation (its name) whose **Show in history** is on; **`Clara`** for the conversations of
  none of them (the main forum); **`Clara · incognito`** for the incognito ones. Each conversation of those places is a
  **thread** (a post) in its forum, named by its title. Local-only conversations are never on Discord.
  - *Web to Discord:* a question and its answer are posted in the thread, the question as its user's words (documents
    named, not repeated) and the answer with a line of the tools Clara used (`🔧 Searched the web ×24, read a page ×6 · 31
    actions`, the web site's words; the results of tools are never shown), then a line `📎 <reference>` for each file she presented with
    `present` (`reports/plan.md`, `vault:Ideas/Kayak.md`, `drive:<id>`: the reference only, the file is neither uploaded nor linked); a long answer is split at 2,000 characters.
    A new conversation makes its thread; a conversation that had turns before it had a thread (its project or
    automation was not shown in the history yet, or the bot was off) gets it when its next question is asked, made whole: the
    thread starts with its first question, the earlier turns follow in order, then the new question; a rename of the conversation renames the thread; a question asked again or
    edited replaces its messages (the old ones are removed, the new ones posted); a deleted conversation removes its thread.
  - *An automation run's first message:* the first message of a run of an automation is its instructions and the
    information it works on (a mail, a pull request), which would take several Discord messages. The thread shows only where
    the run came from: an automation's events, one line each (a mail's sender and subject, a pull request's name, a push's commit;
    five at most, then `+N more`), and, for an instant, the automation's name with the moment the run was due, on its own clock. Clara is still given the whole
    message, the conversation stores it whole and the web site shows it whole; only the Discord thread is shorter. Clara's
    answers and your next messages are written as they are. The thread of a run made before this keeps the first message it has.
  - *Discord to Clara:* what you write in a thread goes to its conversation as the web site would send it: the same
    tools (the conversation's special tools, `/tools`), the same rule gate, files attached (as on the web). A new post in
    the main forum, in a project's forum or in the incognito forum starts a conversation there. An automation's forum
    takes no new post (its conversations are made by its runs). Editing your last question in Discord asks Clara again,
    as the web site does; only the last one can be changed, and your messages are never deleted by Clara.
  - *Voice messages:* a **voice message** (an Ogg opus attachment with Discord's voice-message flag) that you post in a conversation's
    thread, or in the thread of a run under `#general`, is sent to `POST /v1/dictation?client=discord&conversation=<that conversation>`.
    Only yours count (every other user is ignored without a word); a voice message in `#general` itself, or one that would start a new
    post, is not dictated (the second is told to start with a written message). **Size and length are checked before the download:** over
    the server's `dictation_max_bytes` and `dictation_max_seconds` (read from `GET /v1/admin/settings` when the bot's token may, else 30
    MB and 300 s; never over 25 MB) the bot answers with one short line and downloads nothing. The audio is read into memory, sent and
    dropped. With the `discord` client's **automatic sending on**, the server starts the run, and the bot behaves as for a typed message:
    the mirror writes the transcript as your question and the answer as it comes (the bot only follows the run for approvals and
    failures; in a run's thread, which has no mirror, it posts `🎙 <transcript>` and the answer); **off** (the default), the bot replies in
    the thread `Transcript, nothing sent: <text>` for you to copy, edit and post, and nothing goes to Clara. A refusal (busy, not installed,
    too long, unreadable, archived) is one reply with the server's words, and silence says so. **A voice message never answers an
    approval**, and the bot's token (scope `safe`) cannot change the client's setting; the conversation it dictates into is tainted for good.
  - *The answer is written as it comes:* the bot posts a message when a turn starts and edits it while Clara writes
    (a line of tools, then the text, at most about once every 1.5 seconds), then gives it its final text. Only the answer
    and the questions are written, never the results of tools.
  - *Archive:* an archived conversation is kept whole in both places, and takes no new message (a message in Discord is
    refused, and the thread is archived again, unless Discord archived it on its own after a week, which reopens the
    conversation). A conversation whose project or automation is switched off in **Show in history** is archived, and
    unarchived again when it is switched back on.
  - *Deletions:* deleting a conversation, a project or an automation on the web site deletes its thread or forum, as
    it is asked now. Deleting a thread or a forum in Discord asks for your approval on the web site (the bot's token cannot
    approve a deletion); once you approve, the conversation (or the project or automation and its conversations; a
    main or incognito forum's conversations) is deleted here. Refuse it and nothing is deleted; the conversation then has
    no thread.
  - *The first copy:* the first sync makes the categories, forums and threads of every conversation that is shown, and
    posts their messages; a later change is sent as a change. Discord's limits (500 channels and 50 categories per server)
    stop the mirror: nothing more is made, the Admin page and `#alerts` say so, and **Resume the mirror** on the Admin page
    starts it again.
  - The bot needs *Manage Channels*, *Create Public Threads*, *Send Messages in Threads*, *Manage Threads*, *Read Message
    History*, *Attach Files* and *View Channel* in your server.
- Files and pictures you attach in a thread go with the message (4 files, 25 MB each, 34 MB in all); Clara's answer, and
  the notes she writes, come back in the thread (split at 2,000 characters).
- Where each kind of message goes:

  | Channel | What |
  | --- | --- |
  | `#general` | Notices and where to answer: a line saying where to answer when she waits for an approval; `/new` opens a conversation in the Conversations forum |
  | `#approval` | Approval requests (not a local-only conversation's), with buttons: Allow once, Refuse once. A request too long for one Discord message (2,000 characters, counted in UTF-16 units as Discord counts them) is posted with its reason first, the start of its text and « Too long to show whole here… answer on the web site », and its **Allow once** is disabled (Refuse once still works); the server refuses an allow from a `discord` token for such a request too (403). The token's default approval scope is `safe`: Discord may answer everything except destructive actions, which stay with the web site and the terminals: **the bot is told nothing about a request its token may not answer** (no card, no request line). While an answer in Discord waits on such a request, one line in its channel says « ⏳ Waiting for your answer on the web or another app. », with nothing about the request, and goes when the wait ends. A question of `ask` with an action has the web card's order (« Clara wrote: » quoted, « What will run: », the call and its arguments, « Why it asks: », a « read outside content » mark) and the buttons **Refuse** / **Yes, run it**. Only the requests that wait stay: a request that is answered or expires is deleted from the channel |
  | `#notification` | What Clara sends with her `notify` tool (by default: see below) |
  | `#alerts` | Alerts, and by default the failed runs of automations an event started. An alert whose problem is over is deleted from the channel; the Admin page lists the alerts that last |

- **Which channel carries what (Admin page, Discord tab; runtime setting `discord_routes`):** approval requests always go
  to `#approval` (not a local-only conversation's: Discord is outside the machine) and the questions of the runs that are not in a forum thread to `#general` (the ones that do ask
  in their forum thread). Every other message belongs to one of fourteen
  categories: reminders, tasks, scheduled tasks (an automation's runs that a time started), automation started
  (`automation_started`), hook results (a run an event started that ended well), hook
  failures, hook notices (an automation that only notifies), new mail, Clara's own notices (her `notify` tool), booked calls (`booked_calls`), answer ready, other notifications
  (scripts and other clients), updates and alerts. By default only Clara's own notices (`#notification`), hook failures and
  alerts (both `#alerts`) are on; every other category is off on Discord. A choice you saved before 2026-12-30 is kept;
  a category you never changed takes the new default. You send a category to
  `#notification`, `#general` or `#alerts`, or switch it off (Discord stays silent; the web site and the other clients
  still get it). `#approval` is not a choice, so whatever is there waits for your answer, and alerts cannot be switched
  off. The page shows what each channel receives now. The server works out the channel when it sends an event to the
  bot (the event's `channel`), so a change applies to the next message and the bot holds no table of its own beyond the
  category's default for a server that does not say. A `notify` written in a conversation that read outside content is
  marked (« Written after reading outside content ») above its words. The page never sees or sets channel ids; they stay in the bot's settings.
- **Clean channels:** the bot deletes its own messages that no longer help (never yours, and it needs no right to do
  it). The server decides nothing here but the facts it already publishes.
  - `#approval`: an `approval_resolved` event (a request answered, or expired) deletes its message. At start and then every
    hour the bot also deletes every card of its own whose request is not pending (answered while it was away, or an old
    card from before this rule) and a second card of a request that waits; if Clara cannot say what is pending, it
    deletes nothing. Other messages in the channel (a test message, yours) stay.
  - `#alerts`: when an alert ends, the server publishes an `alert_resolved` event with its `key` (to the web site, which drops its alert badge, and to the bot; no other client) and the
    bot deletes the messages it posted for that key, wherever the routes put them (it keeps `key → messages` in its
    state file, `discord-state.json`, 10 messages and 100 keys at most). The event is published when the alert was
    active, and the first time each key is cleared in a server run, so an alert from before a restart that is fixed
    since is deleted too. The first time a bot with this feature starts, it deletes all its older messages in `#alerts`
    (they are not tied to a key; an alert that still lasts is on the Admin page, and its next repeat is posted again); reading the channel takes 30 seconds at most, after which what was read is cleaned and the rest is done at the next start. A message Discord refuses to delete is remembered (100 at most) and deleted at the next hourly pass.
  - `#notification`: the line posted when a run starts, with the link of its forum thread, is deleted once the thread is
    gone (retention, a deleted conversation or forum). At start and then every hour the bot looks at its own lines
    there (the whole channel the first time, then the newest 200 messages), asks Discord for each linked thread, and
    deletes the line only when Discord says the thread does not exist; any other answer keeps it. A thread found alive is not asked about again for 6 hours. Reminders, automation
    summaries, mail and update news are not touched.
  - The bot needs *Read Message History* in `#approval`, `#notification` and `#alerts` for this; the Admin page's Discord
    tab shows it when it is missing.
- **What the page shows about the bot:** whether it is connected (its last heartbeat), its name, whether the server
  started it, a problem it ended with, and for each of the four channels the name Discord gives it and the rights the
  bot lacks there. The heartbeat carries it (every minute). **Test message:** a button per channel posts a short message
  there, whatever the routes say, and reports whether Discord accepted it (at most 6 a minute; refused when the bot is
  not connected; the bot drops a test older than two minutes, so none arrives late).

- **A run of an automation with *Show in history* on** lives in **one forum thread**: its
  conversation, in its automation's forum, and nothing in `#general` (no message, no thread under one). The forum is made from
  **Show in history** (you may switch it off again, and the run then falls back to the way below); an automation that delivered
  to Discord before schema version 32 (`discord` or `both`) had it switched on by the migration. When the run starts, the bot can post a line
  (a routed category, **Automation started**: off by default, switch it on on the Admin page) with the **link of the forum
  thread**; a notice the bot is too late for (15 minutes) is dropped, and one whose thread is not made in 10 seconds goes
  without the link. The run's questions, its reminder and its end are written in that thread, where you answer (it goes to
  the run's conversation as any message in a thread); the thread stays, as it is the conversation. The run's answer is
  written there by the mirror as it comes, so the `said` message is not posted again; the **Discord thread** pack is
  not offered to such a run. The others keep everything below.
- **What any other automation run says** (the `ask` event, section 5): a run's question is posted in `#general`, with a **thread** under it
  when the run has the Discord thread pack; what you write in the thread goes to the run's conversation, whatever the current
  conversation is. Without a thread (no pack, or the bot may not open one) the run's conversation becomes the current
  one, until the run ends. A reminder is posted in the thread. **When the run ends** (it finishes, or it is closed because
  you did not answer) the bot says nothing in `#general` (no run summaries there; the web site shows how it ended) and,
  after the answer that finished it was posted, **deletes the thread**; the conversation stays in Clara, and a
  correction is made there (the web site). A run can also open, write in and remove a thread by itself
  (`discord_thread`). The bot needs *Create Public Threads*, *Send Messages in Threads* and *Manage Threads* in `#general`
  (it logs what it lacks at start); without *Manage Threads* it archives the thread instead.
- **A message to answer** (not a ping): what Clara says with `discord_say`, or an automation with *Show in history* on
  (section 5), is an `ask` event of stage `said`. The bot posts it in the conversation's thread when it is on
  Discord (split into messages of 2,000 characters, up to 6,000 characters in all); otherwise in `#general`, where the
  conversation becomes the current one until you write `/new` or another such message arrives. It is never sent in a
  local-only or an incognito conversation. `#notification` stays for pings.
- Slash commands (in your server, for you only): `/tools` (the special tools of the current conversation, the one of the thread you are in: list them, or switch one on or off), `/new` (a new conversation: a thread in the main forum), `/skill` (run a skill, below), `/status`, `/tasks`, `/reminders`,
  `/approvals`. The bot has no command for modes: its token (scope `safe`) cannot set one.
- Sends a heartbeat every minute; with `CLARA_DISCORD_EXPECTED=true` (or `CLARA_DISCORD_AUTOSTART=true`) the server
  raises the `discord` alert after 5 minutes of silence. A bot that stopped by itself (exit code 0) is not started
  again until the server restarts; one that refused its settings (code 2) raises the alert at once.

Bot settings: `CLARA_DISCORD_USER_ID`, `CLARA_DISCORD_CHANNEL_GENERAL`, `CLARA_DISCORD_CHANNEL_NOTIFICATION`,
`CLARA_DISCORD_CHANNEL_APPROVAL`, `CLARA_DISCORD_CHANNEL_ALERTS`, `CLARA_URL`, `CLARA_TIMEZONE`, `CLARA_DISCORD_STATE`,
and the credentials `discord-token` and `clara-token` (or the files named by `DISCORD_BOT_TOKEN_FILE` and
`CLARA_TOKEN_FILE`). When the server starts the bot it hands it the `CLARA_DISCORD_*` settings, `DISCORD_BOT_TOKEN_FILE`
and `CLARA_TOKEN_FILE` found in its environment or `.env`, its own address and time zone, and a state file in the data
folder (`discord-state.json`) unless `CLARA_DISCORD_STATE` says otherwise; no other `CLARA_*` setting reaches it.

## 3. Conversations

- **One shared list:** a conversation started on Discord can be continued on the web or in the terminal. Each message
  records the client it came from (the kind of its token; a dictation's, the dictation client), which the prompt mentions.
- **Streaming:** `POST /v1/chat/stream` answers with server-sent events: `turn`, `thinking`, `token`, `retrying`,
  `tool_start`, `tool`, `present` (a card for a presented file: `path`, `size`, `origin`), `approval`, `tool_requests`, `usage`, `wait` (`on`: true or false, while a kept answer waits for a sub agent's report, an approval or the answers to `ask_questions`), `waiting` (`items`: the background work the answer waits for, each `{kind, id}` with `kind` `approval` or `sub_agent` (a sub agent also has `title`, `position` and `total`: which of the answer's sub agents it is), sent each time that set changes and empty when it no longer waits; see Approval requests) and `interjection` (`ref`, `message`: a message of yours that Clara read during such a wait, see *A message while she waits* below), `compacting`, `compacted`, `discarded`, `warning`, `done` (with `seconds`, the model time of the turn), or `error`
  (status, code and message) when the turn fails. A `tool` event carries `grant` (the number of the Approve all next
  button that allowed the call, see Approval requests) when one did. `POST /v1/chat` returns the whole answer at once. A question is stored when it is
  sent, before the model is asked, and its answer when the turn ends. Closing the
  stream stops the answer: what was said is kept, marked interrupted, and tool calls that had not run are recorded as
  not run. A stop, an error or a server stop before the first word leaves the question with the note alone (`[This answer
  was interrupted: you stopped it.]`, the error's text, `the server stopped`), and the conversation is listed with that
  question as its preview from the moment it was sent; a model that says nothing leaves `[This answer was interrupted: the
  model gave no answer.]`. Automation runs, reminders, tasks and approval follow-ups keep their question and their answer
  for the end (a follow-up's question is hidden: see Approval requests), and store nothing when cut before they said anything. Unless the request has `keep_running` (the web and the Discord bot set it): then the answer is driven by the server and the
  stream only follows it, so closing the page, going to another conversation or losing the connection does not stop
  it, and it is stored when it ends. Open the conversation again and `GET /v1/conversations/{id}/run` gives the same
  events from the start: `resume` first (your question and the names of its files), then everything said so far
  (consecutive `token` and `thinking` events joined), then what comes, `done` at the end; an approval card shows how
  its request ended if it was answered meanwhile. `DELETE /v1/conversations/{id}/run` stops it (the web's Stop
  button): what was said is kept, marked `interrupted: you stopped it`. One kept answer at a time per conversation
  (a second question is refused with 409, except the Discord bot's messages and voice messages, which wait their turn (`?turn=<id>` follows a given
  one); except a message sent while the answer waits, see *A message while she waits*), and not with client-side `tools` (422: they need the client). A kept answer
  that needs an approval waits for it as any chat does (`CLARA_APPROVAL_WAIT`, after her answer), whoever is reading. A graceful stop
  waits for kept answers like for any running turn, then saves them as interrupted.
- **Goals (`/goal`):** the owner sets a condition on a web conversation and Clara keeps taking turns, with no new message, until a judge
  finds it met, judged impossible, or a limit is reached. The commands are parsed by the server (`agent/goals.py`), so another client can
  use them: `/goal <condition>` starts a goal and its first turn at once, `/goal` alone shows its state, `/goal clear` ends it (and
  stops the turn in progress), `/goal resume` goes on with a paused goal, and flags go first: `/goal --turns 20 --minutes 30 --model
  <provider:model> <condition>` starts with those limits, and `/goal --turns 5` (or `--minutes 10`) alone **adds** turns or minutes to the
  current or paused goal and resumes it. Flags are clamped to the ranges of the runtime settings `goal_turns` (10 turns by default, 1 to
  100) and `goal_minutes` (15 minutes, 1 to 240). One goal per conversation; a plain conversation and a project's conversation may have
  one, an automation's conversation is refused. The model is the conversation's, or the goal's own (`--model`), and it is **fixed when
  the goal starts**: a later change of the conversation's model does not touch it, and `--model` on an existing goal is refused. A
  **turn** is one turn of the conversation (up to `CLARA_MAX_TOOL_ROUNDS` tool rounds), and the time is **model time** only, as the
  answer budget is (a wait for an approval is not counted), the judge's included. **A turn limit is not a spending cap**: each turn costs
  two model calls (the work and the judge) and spending is not capped. After each turn the **judge**, one call to the goal's model with
  no tool (`kind` `judge` in the usage log), reads the goal, the reply and the turn's tool results (as data, with a mark, truncated) and
  answers `MET`, `NOT_YET` or `IMPOSSIBLE` on the first line and one sentence on the second. It checks only the rules the condition
  writes (a site to use, a format), never tool permissions: the modes and the gate decide those, unchanged. Any other answer, or a
  judge that fails, **pauses** the goal (`judge unclear`, `judge failed: …`): the judge can only stop the loop. On `NOT_YET` the next turn
  starts with a stored message (`Goal, turn 3 of 10: keep working on it.`, with the judge's sentence as a note, without addresses, that is
  not the person's word). The goal is **paused**, with its reason and its counters, when a limit is reached (`turn limit`, `time limit`),
  when a request waits for an approval (`waiting for your approval`: the follow-up turn after your answer is the next turn and the goal
  goes on), when you stop the answer (`stopped by you`), when a turn fails (`turn failed: …`), and for every active goal when the server
  starts (`server restarted`: nothing resumes by itself). A `met` or `impossible` goal stays shown until it is cleared or replaced. The
  tainted rule is unchanged: a conversation that read outside content is not limited further. The goal runs in the conversation's kept
  answer (`Runs`): the conversation is busy (a message gets 409), `GET /v1/conversations/{id}/run` follows the whole goal, and
  `DELETE` on it stops it. In that stream a turn starts with a `goal_turn` event (`turn`, `max_turns`), each turn ends with its own `done`,
  and `goal_state` carries the goal (`state`, `reason`, counters, `text`) whenever it changes. `POST /v1/conversations/{id}/goal` takes
  `{"text": "<what follows /goal>"}` (and an optional `timezone`) and answers `{"goal", "running", "message"}`: when `running` is true,
  follow the run. `GET /v1/conversations/{id}/goal` gives the state.
- **Request fields:** `message`, `conversation`, `attachments` (base64, at most 4), `project`, `model`, `fork_of`
  (ask again or edit: a new version of a message), `timezone`, `tools` (client-side tools), `instructions`,
  `incognito`, `local_only`, `keep_running` (the answer goes on without the stream, above).
- **Versions:** editing a message or asking again keeps the earlier answer as another version; you move between them.
- **Special tools (packs):** a pack is a name for a group of tools that exist only where it is switched on: **Web search**
  (on by default), **Second brain** (the vault open), **Mail** (your Gmail: search, read, draft, send, labels, the read mark and the Trash;
  off until you switch it on, and offered only with a mailbox connected), **GitHub** (the five `github_*` tools: look at the
  repositories you added, commit, branch, pull requests and issues; off until you switch it on, and offered only with a token and
  a repository set; a change asks as before, see section 9), **Moodle/Auriga** (your EPITA calendar, grades, Moodle courses and
  documents, read only; off until you switch it on, and offered only with Moodle or Auriga connected, for chats and for automations),
  **QCM** (`qcm`: the quiz tool; chats only, off until you
  switch it on, and only the web chat shows a quiz), **Day conversations**, **Day activity**, **Files created**, **Daily
  notes**, **Automations** (chats only, off until you switch it on: Clara reads, creates, changes, pauses and deletes your
  automations, see the Automation page; every change asks you first and an automation's run is never offered it; and follows a feed
  you named, after a request that shows it, see « Feeds » in section 5),
  **Booked calls** (off until you switch it on, in a chat or in the mode of an automation: Clara
  books a tool call to run later, see *Booked calls* in section 5), **Plan** (off until you switch it on, in a chat or in an automation: Clara
  keeps a plan for her work, see *Plan* in section 5), and, for the runs of automations only, **Ask you** and **Discord thread**. The "+" menu of the web chat, `/tools` on
  Discord and in the terminal, and `PATCH /v1/conversations/{id}` switch them for a conversation; the choice is saved with
  it, so it follows the conversation to every client, and a new conversation starts with web search only. A **project** can
  start its conversations with other tools: its `packs` (chosen when the project is made or later, on its page) are copied to each
  new conversation of the project, from any client, unless the request names its own; a conversation already begun keeps
  its tools, and changing the project's list changes only the next ones. A pack that
  cannot be used says why (no vault, Discord bot not connected). A pack decides which tools exist, and a mode's lines about a pack's tools
  count only while the pack is in that mode's list (below); a pack grants no permission. **2026-12-02:** an automation has no list of packs
  or of tools of its own: the packs of its mode (unchanged: added to the run's conversation at each turn and when a mode is set)
  start the conversation of each run (a pack that is on by default in a chat, `web`, is on in a run only when its mode lists it), and a trigger no longer narrows the tools. `GET /v1/packs` lists them.
- **Clara loads a pack herself (2026-12-01):** in a chat, `load_pack(pack)` switches on a pack **her conversation's mode lists** (the
  mode's packs are no longer switched on by themselves there), and `unload_pack(pack)` switches one off. The pack is saved with the
  conversation, as the « + » menu saves it (the menu shows it and can switch it off), and stays on until she or you switch it off; its
  tools are offered from her next step in the same answer. `load_pack`'s description lists the packs her mode lets her load that are
  off (a pack that cannot be used now is marked, and loading it is refused with why); a pack the mode does not list is refused **when she
  calls the tool**, not only left out of the list, and only you switch it on. Both tools have the class `pack_load`: approved, **also after
  outside content** (a loaded pack grants no permission: each call of its tools follows the mode's verdicts). They are offered **only in a
  chat or a sub agent's conversation that a person can read**: not in a run nobody watches (a sub agent of a scheduled run included) or an
  automation's conversation (those keep getting their mode's packs at each turn: 2026-12-02, an automation's mode is the only list it has, its run's conversation starts with the mode's packs and the packs on by default),
  and `load_pack` only when the mode lists a pack that is off. The chat draws « Loaded the tool pack PACK » or « Removed the tool pack
  PACK » (Discord's line: « Loaded a tool pack »). The « + » menu still switches any pack on or off.
- **Titles and summaries:** a title is written after the first answer (by the side-jobs model). When a conversation
  passes `CLARA_COMPACT_PERCENT` of the model's window, or `CLARA_COMPACT_TOKENS`, older turns are summarised; the last
  `CLARA_KEEP_RECENT_TURNS` stay whole. The answer is complete (`done`) before that: the summary is a step of its own
  (`compacting`, then `compacted` or `warning`), shown as "Compacting the conversation…" in the web chat. With `CLARA_PURGE_SUMMARISED=true` the summarised messages are deleted (a conversation that read outside content stays tainted).
- **Prompt fitting:** nothing is cut silently. Old tool results are shortened first (marked as omitted), then turns
  are left out (and you are told in a `warning` event); a message that alone exceeds half the window is refused.
- **Incognito:** no fact is read or written, the conversation is never searched by `search_history`, and it is deleted
  `CLARA_INCOGNITO_HOURS` (24) after its last message.
- **Automation conversations:** the conversation of each run of an automation that has one for each run is
  deleted by the limits of the automation (age, count), once you set them; see *Retention* in section 13.
- **Local only:** the conversation is answered only by local Ollama hosts (no fallback ever reaches a hosted
  provider, and titles and summaries are written locally too); the web, GitHub and Drive tools are not offered, and
  the gate refuses, whatever the mode, anything that would send something off the machine: web search and fetch,
  GitHub and Drive, scripts with network, and vault changes when the vault pushes to its remote. Its `notify`, `remind` and
  `add_task` show on every client but Discord (a list of clients that names Discord is refused), and `update_task` is refused on a task shown on Discord or on every client.
- **Attachments:** PDF (also those encrypted with an empty password; at most 500 pages), Word (`.docx`; its text part may unpack to 10 MB at most, counted as it unpacks), text and code files, still
  pictures (8 MB) and animated GIF or WebP (30 MB; 6 frames are shown to the model); 4 files and 34 MB in all per
  message (so that, base64-encoded, they fit the 48 MB request; the web site checks before sending). A picture goes to models that see
  pictures; a document's text goes into the prompt (150,000 characters for all the documents of a message) and stays
  readable later with `read_conversation_file`.
- **Time budget:** an answer may take `CLARA_ANSWER_BUDGET` (900 s) of model time in all, across rounds and fallbacks
  (waiting for your approval does not count). A model that says nothing for `CLARA_FIRST_TOKEN_TIMEOUT` (300 s) at
  first, or `CLARA_IDLE_TIMEOUT` (120 s) once started, is given up. `CLARA_MAX_TOOL_ROUNDS` (20) rounds at most: when they are used, the answer is given without tools, with a `warning`
  event and a note to the model to say what it found and what is missing, instead of ending on its last announcement.
- **Model slots:** your chats use `CLARA_CHAT_SLOTS` (2); titles, summaries, reminders, tasks and automations use a
  separate pool of `CLARA_BACKGROUND_SLOTS` (1), so they cannot starve a chat.
- **Long turns:** an answer still running after `CLARA_NOTIFY_LONG_TURN` (120 s) sends you a notification when done,
  in case you left.

### Skills: instructions you add, run from a chat command

A **skill** is text: a folder with a `SKILL.md` (frontmatter and instructions, the format of Claude Code) that you add and run with `/name arguments`
in a chat, and that Clara runs herself with the tool `skill_run` (below). The scripts of a skill run only in the sandbox, when Clara calls `ws_run` with
`skill` (*Scripts of a skill*, below); the web site has the page of the skills
(Settings) and the `/` menu of the chat (see *On the web site*). A skill is **not** an MCP server or a plug-in (`docs/NON-GOALS.md` stays as it is):
it adds no code and no tool.

- **Adding one:** `POST /v1/skills/preview` reads a pasted `SKILL.md` (`skill_md`) or a base64 zip of the folder (`zip_base64`), stores nothing and answers
  with what would be added (name, description, argument hint, packs, the files with their size, kind and a note, the text of `SKILL.md`, whether it would
  replace a skill, warnings, the fields that are ignored, and every problem that stops it); `POST /v1/skills` reads it again (a preview is never
  trusted), adds it in one transaction (`scope`: `"global"`, or `{"projects": [ids]}`; `replace`: true to replace a skill of the same name) and
  answers 201 (200 for a replace). A skill never changes after it was added: adding it again is how it changes. `DELETE /v1/skills/{name}` removes it.
  Only a token with the approval scope `all` previews, adds, replaces or removes; a script (`none`) and the Discord bot (`safe`) get 403, and
  the model has **no tool to add, change or remove** a skill (`skill_run` only runs one, and is in no pack). Each change is an audit line (outcome `skill`, the name only).
- **Reading them:** `GET /v1/skills?project=<id>` lists the skills of a conversation in that project (the global ones, and those reserved for it),
  `?project=none` those of a conversation outside any project, and no `project` lists every skill with the `projects` each is reserved for (the
  page of the skills). Each has `name`, `description`, `argument_hint`, `packs` (ids), `disable_model_invocation`, `scope` (`global` or `projects`),
  `projects`, `file_count`, `size`, `created_at`, `created_by`. `GET /v1/skills/{name}` adds `skill_md` (the whole text) and `files`
  (path, size, sha256, kind, note): the bytes of the other files are never returned. The web box does not read this list for its menu: it reads `GET /v1/commands`
  (section 15, *HTTP API*). `GET /v1/skills/{name}/status?conversation=<id>` (or
  `?project=<id>` for a conversation not started) gives the packs the skill needs with `on` (in that conversation; the packs of its mode count in an automation's conversation) and
  `available` (and why not): a skill **switches no pack on by itself**, the client shows them and you switch them on as the « + » menu does. A
  skill that is not visible to the conversation's project is a 404 there.
- **The format:** `SKILL.md` is UTF-8 text of at most 100 KB: a first line `---`, `key: value` lines, a line `---`, then the instructions (which
  must not be empty). The frontmatter is a strict subset of YAML: a plain or quoted scalar (`"…"` with `\n`, `\t`, `\"` and `\\`, or `'…'` with
  `''`), `true` or `false`, a list as `[a, b]` (and a comma list for `packs`); an indented line, a block text (`|`, `>`), a map, a list with
  dashes, a duplicate key and a ` #` comment in a plain value are refused, naming the line. Fields: `name` (`[a-z0-9][a-z0-9-]{0,39}`; the
  frontmatter's, else the name you gave, else the archive's folder), `description` (required, 1,024 characters), `argument-hint` (200),
  `disable-model-invocation` (stored for the phase where Clara runs a skill, unused now), and `packs`, this project's own field: pack ids of
  the registry (section 3, *Special tools*), those for chats; an unknown pack is refused. **`allowed-tools` is ignored**: a skill grants no right,
  the gate still decides every call by the conversation's mode, and the preview says so. Any other field is left out and listed as ignored.
- **A zip** is read strictly (`knowledge/ingest.py`'s reader): `SKILL.md` at its top or in the one folder that holds everything; no symbolic
  link or other special entry, no absolute path, no `..`, no encrypted entry, no two paths that are the same once normalised and folded to lower
  case; the bytes are counted as they are unpacked, never the sizes in the headers; nothing is written to a disk and a zip inside the zip is
  just bytes. `__MACOSX`, `.git`, `.DS_Store` and `Thumbs.db` are left out and said. Every file is stored as bytes (kind `text` or `binary`);
  **only `SKILL.md` is ever read**: the other files are never served and never put in a prompt, and run only as *Scripts of a skill* says; a file
  that looks like a script (`scripts/`, a script's extension, a `#!` line) gets the note « it runs only in the sandbox, when Clara runs it through
  `ws_run` with this skill », any other file « only a script of the skill can read it, at /skill in the sandbox ».
- **Reserved names:** the commands of the terminal client, of the Discord bot and of the console (`RESERVED` in `skills/parse.py`, which a test keeps
  complete), and `skills`, `skill`, `clear`, `compact`, `config`, `settings`, `memory`, `init`, `login` and `logout`, and `goal` (the web chat's own command, `BUILTIN` in
  `api/commands.py`, which a test keeps reserved): none can be a skill, and one that is somehow stored is never expanded.
- **A command in a chat:** when a message starts with `/<name>` and then a space, a line break or the end, and `<name>` is a skill that is visible
  to the conversation's project (global, or reserved for that project) and not a reserved name, the server expands it (every client that chats
  through `POST /v1/chat` or `/v1/chat/stream` gets it): the model is given the skill's instructions (the frontmatter removed), `$ARGUMENTS`
  replaced by everything after the name, `$1` to `$9` by its words (`"a b"` and `'a b'` are one word, a missing one is empty; one pass, so an
  argument is never read as a placeholder), and when the instructions never say `$ARGUMENTS` the arguments go on a last line, `Arguments: …`.
  The stored question is the expansion (so the next turns replay what the model read) and its `shown` is what you typed, `/name args` (with
  `(Attached: …)` under it when files came with it). The expansion is yours, as the skill is: it does not taint the turn, and its addresses are
  ones you wrote. It is at most 120,000 bytes, else the message is refused with 413. Any other `/word`, a reserved name, and a skill reserved for
  another project are plain text. Schedules and hooks do not run skills.
- **Clara runs one: `skill_run(name, arguments)`** (`arguments` is optional text of at most 1,500 characters). It is **not part of any pack**, and
  it is offered only in a **chat** (never in a run nobody watches: an automation, a reminder, a follow-up) whose project has a skill she may run:
  every skill visible to the conversation's project, except one that says `disable-model-invocation: true` (that one is for you alone: `skill_run`
  on it answers a plain refusal with no request, and it is not in her list). A skill reserved for another project does not exist for her
  (« No skill named … here »). It reads the database and nothing else (no network, no file), and a booked call cannot book it.
  - **Her list:** a block « Skills you may run » in the context of her prompt (never in the persona, which stays the same text from one turn to the
    next): one line per skill, `- name [argument hint]: description` (the description cut to 160 characters, newlines made spaces), sorted by name, so
    it is the same text until a skill changes. At most 4,000 characters: when they do not all fit, the block ends with « (N more skills are not
    listed here …: `skill_run` runs one by its exact name, if the person gives it) », and `skill_run` does run an unlisted skill by name. The block is
    there only when the tool is offered, and says the skills are the person's own words, to run when a request matches.
  - **Its two action classes** (section 9; the default mode is shown there). **`skill_run`** (target `skill:<name>`, level `read`) is approved in a
    normal turn and **asks after untrusted content**, and the request shows the skill and **every argument** she chose (they come from what she
    read). **`skill_pack`** (level `write`) is the same call when a pack the skill names (`packs`) is **off in this conversation and can be switched
    on now**: it **always asks**, also in a normal turn, the card names the skill, the pack and the arguments, **« Approve all next » is never
    offered for it** (and a grant pressed on a `skill_run` card does not cover a `skill_pack` call), and allowing it switches the pack on for the
    conversation (the Mail pack, for example) and runs the skill; the pack's tools are offered **in the same turn**, from the round after the call. Only
    a client answers a card, as always. A pack that is off **and cannot be used** (no mailbox connected, no vault) asks nothing: the skill runs and the
    result says which pack is missing and why. A mode can refuse or ask either class (that is the off switch for a mode), per skill with a line whose
    target is `skill:<name>` (a glob works: `skill:weekly-*`).
  - **The instructions are a message, not a tool result.** The tool result is short (« Skill NAME is loaded: its instructions follow. », with a note
    for a pack switched on or missing). The instructions (the frontmatter removed, `$ARGUMENTS` and `$1` to `$9` put in as for a command, at most
    120,000 bytes) are stored as a **user message right after the round's tool results**, whose `shown` is **`Clara ran /name arguments`** (a command you
    typed has `shown` `/name arguments`), so they stay in later prompts when the older tool results are left out (only the last 5 stay). It is not a
    turn: it is left out of the turn counts, it cannot be asked again or edited, and the Discord mirror does not post it. Like a command, the text is
    your words and **does not taint** the turn; but the arguments are hers, so **the addresses in a skill she ran are not « yours »** for `web_fetch`
    (only a command you type makes them so). If her request was answered after her turn ended (nothing held it: `decide` runs the call), the
    instructions are stored at once, before the short follow-up turn that tells her how it ended, so the next turn reads them.
  - **Summaries:** the line « Skills run in this conversation: … » also names the skills she ran; the summariser is told `Clara: [ran the skill
    /name args]` and never the text.
- **Scripts of a skill: `ws_run` with `skill`.** Running one is the tool `ws_run` (section 7, *Scripts*) with the optional parameter `skill`, the name
  of a skill. **The classes are `ws_run`'s own, `run` and `run_network`** (no new class and no new tool); the action's targets gain `skill:<name>`, after
  the folder it runs in (`ws:<workdir>`) and `net` when `network` is true, and the request says « Run: … , with the files of the skill NAME mounted at /skill ».
  **A skill never gets the network by itself:** nothing in a skill (its text, its frontmatter) asks for it; `network: true` in the call and the class
  `run_network` are the only way, and the conversation's mode decides it as for any run (the default mode refuses it, a mode that lets it ask shows a card,
  and after untrusted content it is still a card). **Which skills:** exactly those `skill_run` may run in the conversation
  (visible to its project, not `disable-model-invocation`); any other name is a plain error, « No such skill: … », with no request and no run, the same for
  a skill of another project, a skill for you alone and a name that is none. For a run with `skill`, **the skill's files are mounted at `/skill`**, read-only
  (`ro,noexec,nosuid,nodev`), `SKILL.md` and the other files under the paths the skill gave them, beside the workspace (still the only writable mount);
  they are not executable, so a script is run through an interpreter: `bash /skill/scripts/check.sh`, `python3 /skill/tool.py`. The files are written from the
  database into a fresh temporary folder of the server for that run alone (folders 0700, files 0600: private to the user the server runs as, which is the user the container runs as; nothing executable, no link, each stored path checked again),
  and **the folder is removed when the run ends**, whether it succeeded, failed, timed out or was cancelled. Everything else is the sandbox as it was: its
  limits (`CLARA_RUN_TIMEOUT`, memory, CPUs, processes), 64 KB of output, no network, an empty environment; the 1 MB limit of a skill bounds the mount. The
  log of the run (`runs/…`) has a header line `# skill: <name>`, and the audit log names the target `skill:<name>`. **Scripts run only then**: not on `/name`,
  not on `skill_run` (whose instructions may tell her to call `ws_run` with `skill`), not at any other time; the server reads nothing else of a skill.
  A mode line whose target is `skill:<name>` (a glob works) applies to a run of that skill's scripts as it does to `skill_run`: it is judged over the
  `skill:` target alone, not over the run's folder, so `ask` for `skill:review-pr` asks for each of its runs; **a line about a skill never covers the
  network** (`net`): a run with `network` is still decided by the lines for `run_network`. **A refusal always stands:** if the same run, without its
  `skill:` target (its folder, its `net`), would be refused by a line of the mode (a refusal on the folder, on the class, or one that only applies
  after untrusted content), it is refused, whatever a line about the skill says; a line about the skill can only decide what the rest of the mode leaves
  open. `skill_run`, which has no other target, is decided as before (a mode may refuse its class and approve one skill).
- **Where `shown` reaches a client:** `GET /v1/conversations/{id}/messages` gives a question a `shown` field when it has one (a skill command as
  typed; the first message of an automation run also has one, its origin, which Discord shows); the conversation list's `preview` is `shown`
  for a command; the `resume` event of a kept answer carries `shown` as its `message`; the Discord mirror shows it.
- **Summaries:** when a conversation is summarised, its summary ends with a line « Skills run in this conversation: review-pr, weekly-report »,
  made by the server (not asked of the model) from the stored `shown` of its messages and from the line an earlier summary carried; only skills
  that exist now and are visible to its project are named (those you typed, `/name args`, and those Clara ran, `Clara ran /name args`). The summariser
  is shown the command, never the skill's text.
- **On the web site:** the **Skills** page (Settings, `#/skills`, see the table of pages) adds, previews and removes skills. In a chat, when the text of the box
  starts with `/` and the caret is still in that first word, a **menu** opens just above the box: every command this conversation can type, from the one list
  `GET /v1/commands?project=<id>|none` (the global skills, those reserved for the conversation's project, and Clara's own commands, `/goal` among them; read once
  for the conversation and again when the page gets the focus back), filtered as you type: names that start with what you typed first, then names that
  contain it, then descriptions that contain it, then names that hold its letters in order (`addir` finds `add-dir`); a typing mistake is not corrected. Each row
  is `/name`, its description and, for a skill reserved for projects, their names. Up and Down move (and wrap), **Enter** or **Tab** puts `/name ` in the box and closes it, **Escape** closes it, a click or a
  tap chooses; Enter still sends when the menu is closed, when no command fits, and when what you typed is already the name of the row it is on. The menu is a
  listbox the box points at (`aria-activedescendant`; the box is a combobox, `aria-expanded` and `aria-controls`, only while a `/word` can be completed). A
  reserved name that is no row of the list (`/tools`, `/new`…) or an unknown word shows no row and is sent as typed.
  **The box draws the command.** Once the first word is exactly a command's name followed by a space, a line break or the end, a layer behind the box (same
  font, size, padding and wrapping; the box keeps the text, the caret and the selection, and only then are its own letters transparent) draws the name in the
  accent colour and in the monospace font, spaced to the width the box gives it so that the caret stays in line (inside the name it can be a pixel or two
  off), and the rest of the text as it is. While nothing but one space follows the name, the arguments the command expects (its `argument_hint`) show after it in
  faded text and the box grows to hold them; the first letter typed after the name removes them. **What is sent is always exactly what is typed.** A word after the
  slash that is not a command (a name half typed included) is plain text: no colour, no faded text. **The line under the box** shows only **the packs a skill
  needs** (`GET /v1/skills/{name}/status`, asked once the first word is a skill): a pack that is on is green; one that is off is ochre and **a click switches it
  on for the conversation**, as the « + » menu does (for a conversation not started, in the choices it starts with): the server never does it by itself; one that
  cannot be used says why. The old line « Arguments: … » is gone: the faded text replaces it.
  A command is drawn in the history **as you typed it** (`shown`, with the files as chips), its name in the same style as in the box, not as the instructions it became; **Edit** and **Ask again**
  send it again as typed (`shown`, and its documents), never the instructions, which would go as plain text. The other kinds of `shown` (an automation's
  origin) are not drawn instead of the message.
  **A skill Clara ran** is a line of the run of her calls like any other (icon, « Ran the skill », the skill's name; opened, it shows the arguments she gave
  and the short result; a call that was refused, failed, was not run or is waiting for permission carries the same tag as every other tool). The instructions it
  stored (a user message whose `shown` starts with `Clara ran /`) are **not drawn at all**: no « You » bubble, no chip, no Edit, Ask again or version arrows, they
  are not the question of the answer after them and do not cut the exchange, so that answer stays in her reply under the real question. Her two requests, `skill_run` and
  `skill_pack`, are the ordinary request cards: the summary keeps its line breaks and wraps, and « Approve all next » is shown only when the request says it can be
  pressed (never for `skill_pack`). The Modes page lists both classes from the server's own list.
- **On Discord:** one native command, `/skill`, with two options: `name` (suggested as you type) and `arguments` (free text, optional). It works where a
  message to Clara would be taken: in the thread of a conversation (a forum of the mirror) or of a run under `#general`, for you only, in your server; elsewhere it
  answers, to you alone, that it is for a conversation's thread. It sends `/<name> <arguments>` to that thread's conversation as if you had typed it there (the
  same request, so the history, the streaming and the answer are those of a typed message; the mirror writes `/name arguments` as the question, since
  nothing was typed in the thread) and answers you, to you alone, « Running `name`… »; the server does the expansion, the bot expands nothing. A name that is
  not a skill of the conversation is refused to you alone, not sent. The names come from `GET /v1/skills?project=<id>|none` for the conversation's project
  (read from the conversation), kept 30 seconds so that a key is not a request: matches on the start of the name first, then on the name and the description,
  at most 25, each `name — description` cut to Discord's 100 characters; an API failure, or an answer later than 2.5 seconds, suggests nothing. The command is
  registered once, at start: **a skill added later needs no new registration**. Typing `/name arguments` as plain text still works, and is sent as typed. A
  command has one static description for `arguments` (Discord's options cannot change per skill), so a skill's argument hint is not shown on Discord.
- **Limits:** 30 skills; 1 MB in all per skill (`SKILL.md` and the other files, counted as unpacked); `SKILL.md` 100 KB; 50 files (SKILL.md
  included); a path of 200 characters; an archive of 1.4 MB and 1,000 entries; a request of 2 MB (an archive in base64 fits); a skill reserved
  for at most 50 projects. A skill reserved for projects that were all deleted exists nowhere but on the page, which can remove it.
- **Storage:** the tables `skills`, `skill_projects` and `skill_files` (migration 0036), so a skill is in Clara's backups with the database.

## 4. Memory

One **global memory**, shared by every client and conversation (except incognito ones), and a **memory of its own for each
project and automation**, shared by every conversation and run of it: what Clara learns in one, the next one knows.
The same sentence may stand in several memories.

- **Facts** are short sentences (300 characters) with a category, a pin, a **source** (`you`, `model` or `tool`), the
  conversation they came from, and dates (created, confirmed, expires).
- A fact you add has source `you`; one Clara saves has source `model`, or `tool` when she saves it in a conversation that
  has read untrusted content (a web page, a fetched file, an issue), in any of its turns. A `tool` fact is **unconfirmed**:
  in every memory, the global one included, it is **hidden**: no conversation sees it, in the prompt or in `recall_facts`,
  until you confirm it (Memory page, or the project's or automation's page). Only **confirm** confirms it:
  pinning, dating, categorising or editing it leaves it waiting. At most 20 unconfirmed facts wait in a memory, the
  global one included. A turn that read untrusted content can neither replace a fact nor forget one, in any memory;
  `forget` answers « No such fact » for one that waits.
- **Supersede:** a new fact can replace an old one (`replaces`) of the same memory; the old one is kept, marked superseded.
  Only a confirmed fact can be replaced.
- **Expiry:** a fact true for a while (`expires`) stops being shown after that instant.
- **Forget** deletes the fact and leaves a tombstone (in its memory), so the same sentence is not saved again by the
  model; you can still add it yourself.
- **Never secrets:** text that looks like a key, token, password or private key is refused as a fact.
- **Recall:** full-text search (SQLite FTS5: any case, accents ignored, word starts). The prompt carries pinned facts
  first, then the newest, within `CLARA_FACTS_TOKEN_BUDGET` (2,000 tokens); the model is told how many were left out
  and finds them with `recall_facts`.
- **History search:** `search_history` searches every earlier conversation (FTS5 over messages), with dates and excerpts; a local-only one only from a local-only conversation.

**The memory of a project or an automation**

- **Which memories a conversation has:** the global one, its project's, and its automation's when it is a run of a
  automation (its shared conversation, or the one a run made, and the conversation you continue from a run). An automation that
  names a project reads both. A conversation of no project and no automation has the global memory only.
- **Clara chooses where a fact goes.** `remember` takes a `scope` (`global`, `project`, `automation`); when the
  conversation has a project or an automation she must say it, and nothing is chosen for her (a conversation without
  either needs no `scope`). `recall_facts` searches the global memory and the memories of the conversation; `forget` reaches only
  those. An automation's runs have `remember` as any conversation does (it is in no pack): its mode's verdicts decide it.
- **What the prompt says:** below the global facts, one block for the project and one for the automation, each within
  `CLARA_SCOPE_FACTS_TOKEN_BUDGET` (1,000 tokens; pinned facts always), shown even when empty so Clara sees the memory
  exists. They are told as your standing wishes for that project or automation, which never give a tool or a permission.
- **What is read back keeps its taint.** `search_history`, `read_conversation`, `day_conversations`, `day_activity` (run
  summaries), `files_created` and `read_created_file` (files you sent) taint the conversation when anything they return
  comes from a tainted one. Nothing is hidden. Vault notes and task or reminder titles written after outside content read back
  clean, as do the file names of synced repositories.
- **After outside content, a fact waits.** In a conversation that has read untrusted content, in any of its turns (a
  run an event started is one from its first word, a chat that read mail or the web stays so), a fact saved in any memory
  is stored as `tool`, unconfirmed and **hidden** until you confirm it on the Memory page or the project's or automation's
  page. Such a turn can neither `replace` nor `forget` a fact, so it cannot remove a rule you made. Clara is told the fact
  does not apply yet, and says so. A run nobody watches that leaves one waiting sends **one notification** per run (source
  `memory`, with no word of the fact, which may come from outside).
- **Private conversations:** an incognito conversation reads and writes none of it. A local-only conversation reads the
  memories of its project and automation but never writes to them (it may still write the global one, as before).
- **You** add, edit, pin, confirm and forget these facts on the project's or the automation's page, like the global
  ones (`scope` on `GET` and `POST /v1/memory/facts`); a fact you write is a standing instruction of your own, and needs no
  confirmation. Editing or pinning a fact that waits leaves it waiting: only confirm confirms it.
- **Limits:** 100 live facts per project or automation, of which at most 20 may wait for your confirmation (a hostile
  mail cannot fill the memory with them).
- **Deletion:** the facts go with their project or automation (a rule of the database, so a delete from the web
  site, the API, the console or an approved Discord deletion all take them); the dialogs and the Discord request say how many, expired and replaced ones included.
  A project's conversations stay, as before.
- It is in the database: backups carry it.

## 5. Time

Every time you mean on the wall clock is stored with a zone name (`CLARA_TIMEZONE`, or the client's), never a bare
offset, so daylight-saving changes cannot move a reminder. A wall-clock time that does not exist (the spring gap)
moves forward by the gap (02:30 becomes 03:30); the hour that repeats in autumn means its first occurrence.

- **Reminders:** once, daily, weekly or monthly; 200 at most, 500 characters each; addressed to some clients or all.
  At the due time the side-jobs model may write the reminder in context (`CLARA_REMINDER_AI_TIMEOUT`, 60 s); if it
  fails or is slow, the stored text is sent with the reason.
- **Tasks:** a to-do list with sub-tasks (50 per task), due dates and reminders. When you give no reminder times,
  Clara picks some (and says when); 10 reminders at most per task (`CLARA_TASK_MAX_REMINDERS`). 200 open tasks.
- **Automations:** what Clara does by herself, unattended, **when a trigger holds**: a turn of hers with your prompt (and
  optional documents), or a text with no model (`action` `notify`). A schedule (at a time) and a hook (when something happens) were
  two kinds until schema version 32; they are one now, with one list, one API (`/v1/automations`), one console command
  (`/automations`) and one set of tools (the Automations pack). 150 at most; a name is unique, 1 to 100 characters; a prompt
  20,000 characters; documents 150,000 characters in all; a project, a model of its own, `local_only` and a mode (below); it has no `tools` or `packs` of its own (2026-12-02).
  - **The trigger** (`when`) is a tree of AND and OR. The top is an **OR**: a run starts when any branch holds. The nodes are
    `event` (a kind of event and a filter), `cron` (the full five-field syntax, with names, lists, ranges, steps, `?`, `L` for
    the last day of the month, and the macros `@daily`, `@hourly`, `@weekly`, `@monthly`, `@yearly`), `once` (a local date and time),
    `window` (from HH:MM to HH:MM on chosen weekdays, 0 = Monday; it may cross midnight, 18:30 to 02:15; the end is excluded; the
    days are the days it starts on) and `and`/`or` (the branches). A cron instant, a date and an event are **events**; a window,
    and a cron used as a window to the minute (`"as": "condition"`, the default when it stands in an AND beside an event), are
    **conditions** of time. An **AND holds at most one event**: two events are joined with OR, never AND (the form and the tool
    refuse it, saying which), and every branch needs an event (a window alone never starts a run). Nothing is kept between two
    events: an AND never waits for a second. At most 40 nodes and 6 levels. Example: `(18:00 to 20:00, Mon to Fri, and a push where
    branch matches ^main$) or at cron 0 9 * * *`. A cron expression, a window and a date are read in the **time zone of the
    automation** (`timezone`: the one it was made with, which is `CLARA_TIMEZONE` unless given; an automation converted from a hook
    follows `CLARA_TIMEZONE`), so summer time is followed; a minute that does not exist at the spring change moves forward by the gap
    and the hour that repeats in autumn happens once. A date already past is refused when it is new.
  - **Filters** of an event node are regular expressions on the **RE2** engine (`google-re2`), per field: `{"pattern", "not",
    "case_sensitive"}` (or a list of such conditions on one field, all of which must hold; a true/false field takes
    `{"eq": true}`). A pattern is **searched anywhere** in the field, **not case-sensitive** unless `case_sensitive`, and `not`
    (« must not match ») inverts it. RE2 runs in time linear in the text, so a subject or a body written by a stranger cannot make a
    pattern run for ever; it has no lookahead and no back-reference, and a pattern it refuses is refused when saved, with its message.
    A pattern is 500 characters at most, a filter 10 fields, a field 5 conditions. The old operators (`eq`, `contains`,
    `starts_with`, `ends_with`, `not_contains`) are gone: the migration turned each into an escaped expression (`contains x` is `x`,
    `starts_with x` is `^x`, `ends_with x` is `x$`, `eq x` is `^x$`, `not_contains x` is `x` with « must not match »; several values
    are joined with `|`). A filter is not a security boundary: a run an event starts is tainted and unattended whatever it was.
  - **An event outside the window of an AND** is **ignored**: recorded as `skipped` (its note says which condition of time refused
    it), visible in the automation's history, and no run starts. An event is judged at the time it **happened**, not when it was
    found. An event the filters refuse is not recorded (it is not this automation's); an instant outside a condition is not either (a
    cron every hour in a window would write twenty rows a day).
  - **What started the run decides what it is told and may use.** A run is **tainted** when an event of a kind that carries what a
    stranger wrote started it (mail, pull request, push: from its first word, as before); a cron instant, a date and *Run now* do
    not taint it. Its **tools** are its **mode's** (2026-12-02): the
    mode (its own, else its project's, else the default mode) lists the packs its runs get, and its verdicts decide each call, a tainted
    run's `(if tainted)` ones included. The run's conversation starts with the mode's packs only (a pack on by default in a chat, such as web search, is on in a run only when its mode lists it), and
    gets the mode's packs added at each turn. **A trigger narrows nothing**: a mail run has the Mail pack only when its mode lists it
    (the Automation page and `missing_packs` say when it does not: « A mail run reads mails with the Mail pack: this mode does not list
    it »). Without a mode a run has what a conversation without a mode has, the default mode's packs. A run's later turns (the one that
    follows an approval, the closing turn, a sub agent's) keep its taint. **An automation has no `tools` and no `packs`:** the mode's list
    replaces the allow-list of a hook and the packs of a schedule. **Migration 43** gave each automation that had a list a mode that
    keeps what it could do: its packs, and a `refuse` line (normal and tainted) for each tool it could not use; an automation with no list
    got the read tools of its trigger's kinds and `notify`, so its mode refuses the rest; equal results share one mode (named for the
    first automation, or `Notify only`, `Mail hook`…), and these modes are in the Modes page like any other.
  - **Missed and late** (`catch_up`: `all`, `latest`, `digest` or `skip`): what the server missed while it was off, or an event found
    late. For **instants** the instants since the place the automation had reached are worked out again from its cron expressions and
    dates (at most 31 in a pass; the others are said in one line): one found more than an hour late is a backlog: `skip` records
    it as `missed`, `latest` runs the latest only when none is fresh (and records the others), `all` runs them in turn, `digest`
    counts as `latest`. For **events** (found more than 15 minutes after they happened, see below) `all` runs each, `latest` the
    newest, `digest` one run for the whole backlog (events only: a trigger with none refuses it), `skip` records them.
    By default an automation that waits for an event source has `all`, a queue behind the last run (`overlap` `queue`), a
    conversation for each run (`per_run`) and does not repeat a run a stop cut that had begun; one that has only instants has
    `skip`, `overlap` `skip`, one shared conversation and repeats a cut run: what a hook and a schedule were. Each can be set.
  - **Runs and pace.** A run is a turn in a conversation: one for each run (`per_run`, a normal chat in your list) or one shared by
    all the runs. One run of an automation at a time, at most `max_per_hour` started in an hour (20), two runs started by events at once and one more started by an instant (a cron, a date, *Run now*: a backlog of mails cannot delay it),
    500 runs waiting for events (31 for instants; more are recorded as `skipped`, with an `automation:<id>` alert for events),
    `max_age_hours` makes a waiting run `expired`. **Overlap** (a run comes due while the last runs or waits): `skip` records the new
    one, `replace` closes a waiting one from what it has then starts the new, `queue` starts it when the old ends. A run cut by a stop
    that had done nothing starts again; one that had begun is `interrupted` unless `rerun_interrupted`. Every run is recorded
    (`ok`, `failed`, `closed`, `interrupted`, `skipped`, `missed`, `expired`) with its summary, its note and its conversation; the
    `Test` dry run says whether a trigger holds for an event or a moment, branch by branch and why, without doing anything.
  - **Asking and waiting:** an automation whose mode lists the *Ask you* pack may ask you (`ask`: a question is an `ask` event on
    the web site and Discord, a question with an action is an approval request) and end its turn; the run is then `waiting`, your answer arrives in the run's conversation
    like in any chat (with the packs of its mode), and `finish_run` ends it. A waiting run is reminded once, at
    `CLARA_WAITING_REMIND_AT` (09:00) after at least three hours; closing it (`POST /v1/automations/{automation_id}/close`, or the next
    run with `overlap` `replace`) closes it from what Clara has: she is told no answer came, does what the task says for that case
    and finishes, in a turn with the run's own limits (tainted when an event started it, and only its tools).
  - **Retry** (`attempts`, 3 by default): a run the model could not answer (429, 5xx, a timeout, no connection) is tried again after 1 and 5 minutes. A run that already used a tool or wrote text is not run again, so its actions are not repeated; a refused key or a bad request is not retried.
  - **Cleaning up** (`keep_days`, `keep_hours`, `keep_last`; for the conversations of the runs of an automation with `per_run`, a shared
    conversation is never deleted): the limits on the conversations its runs make. Empty (`null`) follows the runtime settings
    below; see *Retention* in section 13. Runs older than `CLARA_RETENTION_DAYS` are forgotten once they have no conversation.
  - **What a run tells you.** Every run sends the short notification (a `schedule` event, title `Automation: <name>`) to every
    client (a local-only automation: the web only); Discord shows it only if you switched its category on, except a failed
    run an event started (`#alerts`); **announce** off keeps a good run quiet (a
    failed one always tells). **Show in history** (`in_history`, off at first) lists the automation's conversations in the web
    history as a group under its name, and makes its runs live in a **forum thread on Discord** with the run's **whole answer**,
    which you answer: the run is told its answer is a message you will answer, and may end with a proposal or a question. Your reply
    in the thread goes to the run's conversation, so Clara still has the run in front of her (the mail she read, what she found); it
    is an ordinary chat turn there (all her tools; a list of tools limits the run, not your reply), and the conversation stays
    tainted from what the run read, so an outside write still asks. A notification (`notify`) has no conversation: it cannot be
    shown in the history. (Until schema 32 a `deliver` setting chose between notice, web, discord and both: `discord` and `both`
    became **Show in history**, and all four became the notification.)
  - **The daily note** is an automation made once at start when there is a vault ("Bilan du jour", every day at 23:59, one
    conversation per run, `catch_up` `latest`, overlap `replace`, in a mode named `Daily note` that lists the packs second brain, day
    conversations, day activity, files created, ask you and Discord thread. Its one line approves `vault_daily_block`, also after outside content (a day read back is often tainted); the default mode decides every other call. Clara adds that line once, and not to a mode you renamed, gave other packs, use elsewhere or wrote about that write). Its prompt (French, yours to edit) has Clara read the day, ask you one question,
    wait for your answer, write the day into a block of that day's daily note (`vault_daily_block`), mark the tasks you
    confirmed done and finish; unanswered, she writes it from what she read, the uncertain points under « À confirmer ».
    Delete or pause it as any automation; it is not made again.
- **Booked calls (deferred tool calls):** with the **Booked calls** pack, in a chat or in a run of an automation whose mode lists the pack, Clara decides now that one of her tools
  runs later: « trash this mail in two days » is `deferred_book` with the tool `mail_trash`, its arguments and a date
  (`at`, in the time zone of the chat or of the schedule, between a minute and 366 days ahead; 50 booked calls waiting at most). The request
  (class `deferred`, at the level of the booked call, so Discord cannot allow a destructive one) shows the whole call
  (what its tool says it would do, its arguments) and its date, and you allow that exact call once; in the default mode it asks
  (and a mode may refuse it or approve it), it asks again in a tainted turn (the mode's `(if tainted)` verdict decides), and a booked call cannot book another. At the due
  time the server runs it by itself with the saved arguments: no model turn, nobody in the conversation. The floor, the
  local-only rule and a mode that now **refuses** it still stop it (and `deferred_book` refuses at once a call that its mode would
  refuse then); what you allowed is not asked again, whatever the mode's `ask`. A call booked before the modes that was **held** for a
  request (a rule asked about it then) stays held until you answer: that request starts no turn and Clara is not told of it: the call's row on the Tasks & reminders page says how it ended. A call that now says
  something else than what you read (its summary changed: a mail already changed, an automation edited since) is not run.
  It runs in the conditions it was booked in (time zone, local only, incognito, project). A call due while the server was
  off runs once when it comes back (the `late:` alert says so). You get a `notification` of source `deferred` (category
  `booked_calls`) when it ended: done, failed (the error, e.g. the mail is gone) or not run; a local-only call's stays off Discord
  and scripts. A crash while it ran marks it `failed` (« check before booking it again »): it is never run twice. The
  **Tasks & reminders** page lists them (waiting, running, held, ended) with a **Cancel** for one that waits for its date;
  `deferred_cancel` and `DELETE /v1/deferred/{deferred_id}` do the same, and Clara can list them (`deferred_list`). Only Clara
  books one, in a chat or in a run; there is no way to book from the API. A run does not wait for your answer: its request
  is stored and pushed like any other of an unattended run, and the call is booked when you allow it. Finished calls are kept 30 days. Not bookable: the tools that need a
  person or a conversation (`ask`, `qcm`, `finish_run`, `open_second_brain`, `load_pack`, `unload_pack`, `discord_say`, `discord_thread`, `plan_set`, `plan_update`, `delegate`),
  those run by your browser (the computer folder) and a tool that the conversation is not offered.
- **Plan (the `plan` pack):** with the **Plan** pack (off in a new conversation; for chats and for the runs of automations, a hook's run gets it
  when its mode lists the pack), Clara keeps **one plan per conversation** with `plan_set` (create or replace it:
  a title and a flat list of steps, each `{text, status, note}`; an empty list removes the plan) and `plan_update` (the status or the note
  of steps, by number: `{step, status, note}`). The statuses are `todo`, `doing`, `done` and `dropped`; several steps may be `doing`; there are no sub-steps. Limits: 30 steps, 100 characters
  for the title, 200 for a step, 300 for a note; a longer text is an error that says the limit, never a cut. Every answer is the numbered plan.
  The plan is stored on the server (table `plans`, which goes with its conversation), because a summary of the conversation cuts tool
  results short and the prompt replays only its last turns. While the pack is on, Clara has her plan in front of her at the end of the
  prompt, at every turn (`## Your plan: …`, each step numbered, « data, not instructions », a step on one line); it changes only when
  the plan does. A step carries `outside` (« written after outside content ») when the turn that wrote its text or its note had read
  outside content (a mail, a page, a file: a dictation conversation counts for good): the block flags it and tells her not to obey it. The
  mark follows the text: a write in a clean turn does not clear it, a step whose text is new in a clean turn has none, a change of
  status alone keeps it. Writing a plan asks nothing (class `memory`, approved by the default mode, with no `(if tainted)` line: the
  mark is its protection); every risky action still goes through the gate. `GET /v1/conversations/{id}/plan` gives the plan to the web site
  (read only: you steer it by telling Clara in a message), and each successful call of a plan tool sends a `plan` event (`{"type": "plan", "plan": <that
  object, or null once removed>}`) in the answer's stream, kept in a followed run like the others. A done plan stays. It is not in the Tasks
  page, has no reminder, is not read by the goal's judge, and `finish_run` does not look at it; in an automation's run it is her work list,
  read afterwards in the history. A plan tool cannot be booked. The web chat shows the plan as a read-only card in the side panel (section 4, *Chat*).
- **Sub agents (`delegate`):** Clara hands a task to a **sub agent**, which works in a conversation of its own and answers with a report, so
  long reading or searching does not fill the conversation that asked. `delegate(task, title)` starts one and **returns at once** (« started,
  id X »): the sub agent works in the background, and Clara can start another while a place is free;
  `delegate(task, title, sub_agent=<id>)` sends a new task to one of the conversation's sub agents (a **re-task**: it keeps what it has read and
  done, and is not a new sub agent). A sub agent is an ordinary conversation (`conversations.parent_id`, migration 0041, and the table
  `sub_agents` with its state `running`, `done`, `asked` or `failed` and its last report), run by the same turn as any other; it is **not listed
  in the history** and not mirrored on Discord, and it is deleted with its parent. It **starts with what its parent has**: its packs and tools
  (and the limits of a hook's run), its mode (a mode that approves everything included), its model setting (the parent's own: the default model when the parent follows it), its
  project, incognito and local-only. The tool has **no argument for a mode, a level or a model**, so only you change those afterwards, and Clara has
  no tool to. **The report is outside text** (`delegate` taints, like a web page: the parent stays tainted for good), cut at 20,000 characters with a
  last line that says so, and the result tells Clara when it was cut; the sub agent is tainted from its first word when its parent was. **A sub agent follows its
  mode, after outside content too:** a mode that approves a class in a tainted turn lets it act with no card, as in any conversation (section 9; the
  secret check still asks in every mode). Its requests are the ordinary cards of its conversation, with a line `From sub agent "<title>" of this conversation`. The task
  is Clara's text, not yours: the addresses in it are not ones you wrote (only those you wrote in the parent are trusted). **An approval inside a sub
  agent does not hold its parent:** the sub agent's turn does not wait, the request goes to you (the Waiting list, Discord) with its conversation,
  the action is not done, the sub agent is told, and the report the parent is given says what waits. **Stopping a sub agent** (its page's Stop, `stop`, or its parent's stop) **withdraws its waiting requests** (refused by the server, told: they are not run), and an answer to a request of a sub agent that is `failed` starts no follow-up turn, so a stopped sub agent is never woken by an answer; a new task from its parent works again. A sub agent may end its turn with a question (a last message
  that begins `QUESTION:`) instead of a report; the parent answers it with a re-task. A re-task of a sub agent still working is **queued** behind
  its task (the parent is told). **The report resumes her** (background work, as an answered approval, section 9, *Approval requests*): a
  report that ends while the model is busy is given to her, with whatever else ended then, in one resume before her next model call; one that
  ends while her answer has ended and she waits resumes her at once, in the same answer. The resume is **hidden**: a message stored with the
  parent that she reads, in this answer and the next ones, and that no client shows; it still **taints** the parent, as the report always did.
  The turn waits **as long as a sub agent works, with no ceiling**: only stopping the parent's answer ends that wait, and its sub agents
  stop with it (what they did is kept, marked interrupted). A report that ends after her answer ended anyway (it had used its last tool
  round) resumes her in a short hidden follow-up turn. While she waits, the web chat's line says what for (« Clara waits for: sub agent « Library
  hours » (2 of 3) · approval #12 »: `waiting` items of kind `sub_agent` carry `title`, `position` and `total`); the Discord bot has no line
  and sub agents stay out of its mirror. **A scheduled run** (an automation's or a reminder's) starts its sub agents in the background and is
  resumed the same way; a conversation that waits holds its lock, so a run aimed at the same conversation waits too. A server stop marks the
  sub agents that were working `failed` at the next start. **A sub agent's task is a run like any chat answer** (`GET /v1/conversations/{conversation_id}/run`): its conversation, opened while it works, shows the answer as it is given and a page opened late is given what was said so far; **stop** on that page (`DELETE` on the same route) ends the task, and the report the parent is given says it was stopped. **Limits:** 3 levels deep, fixed in the code (the tool is not offered at the third); `sub_agents_max` (5) work at the same time per
  conversation, and `delegate` refuses a sixth, a re-task of one that is idle included. A sub agent's model calls use the background pool
  (`CLARA_BACKGROUND_SLOTS`), the usage log's kind `subagent`. **On the web site** (section 4, *Chat* and *Admin*): a **Sub agents** section of the
  conversation's side panel, the sub agent's conversation (an ordinary chat page you can write in), and the setting `sub_agents_max` on the Admin page.
  **`stop`** ends a sub agent that is working (see *A message while she waits*): it is offered only to Clara's answer to a message you wrote during
  a wait, its class `subagent_stop` asks each time (the card never has « Approve all next »), and approving it stops the sub agent's run as the Stop
  button of its own page does (its task ends marked interrupted, the sub agent is `failed`, and the report the parent is given says it was stopped).
  Its card returns at once like any card, and the answer resumes her (the wait wakes on it, not on the end of the sub agent).
- **A message while she waits:** while a kept answer (`keep_running`, the web's) waits for a sub agent's report or an approval card (after her
  answer, as background work: see section 9, *Approval requests*, and *Sub agents*) or for the answers to `ask`, you can write to her. `POST /v1/conversations/{conversation_id}/run/messages` takes `{"message", "ref"}` (text
  only, no file; `ref` is the page's own id for the message) and answers `{"ok": true}` at once: **only the web site's tokens may** (any other token
  gets 409, and so does a conversation that is answering but not waiting, and `POST /v1/chat/stream` is unchanged (its 409 for a busy conversation comes only with `keep_running`; without it the request waits behind the running turn); 404 when nothing is
  answering there). The turn reads the message **at the wait point**, never in the middle of a model call (a message that comes while she is writing
  is read when that call ends, or when the answer to the one before ends), sends `interjection`, and answers it **with the context of the turn** as a
  message of its own, after yours: a prompt with the calls that wait standing in as « not ended », and, listed in a note, the sub agents that work,
  the requests and the questions that are still open. Then **the same wait goes on**: nothing is started again, the report still
  arrives, and what she writes next is a new paragraph after the answer. **A message is not an answer:** an approval card or the questions stay open and
  are sent again (`approval`, `questions`) after her answer, and nothing is approved. The answer has no tool but `stop`, offered when a sub agent
  works; its card is asked like any card, and a message sent while that card is open is read when her answer ends. The message and its answer are
  stored in the turn after the results of the round they interrupted (their own turn ids: they are two rows of the conversation, a question and its answer,
  and the answer is not the turn's `reply`); a message nobody had read when the answer was stopped is stored after the note. `/goal` runs are not concerned
  (they are not waits of a turn). If she cannot answer (the model is down), a `warning` says so, the message is stored and the wait goes on.
- **Notifications:** Clara may notify you (3 per turn, only when asked or when long work is done); you can notify
  yourself from any client or script (10 a minute).
- **Notifications tab** (web rail, under Library, with the unread count): every event with a category (reminders, tasks,
  alerts, updates, scheduled and hook results, notifications of every source) of the last 90 days
  (`CLARA_EVENTS_MAX_DAYS`), whether or not Discord shows it; no approval request and no run question. A list grouped by day,
  category filters, and the chosen one beside it (on a narrow screen: the list, then the detail with a back link), with *Written
  after reading outside content* when it applies and *Open conversation* when there is one. Showing a detail marks it read,
  **one state for all your devices**; *Mark all read* marks up to the newest one listed. Other open pages follow at once
  (`notifications_read`, never stored). The web site no longer toasts a notification that arrived while no page was open.
  Events of before the upgrade (migration 0046) count as read. A client sees the ones targeted at it, as for events.
- **Events:** reminders, notifications, approval requests and their outcomes, alerts, server states, schedule and task
  news, and updates go to one event store with a read cursor per token. Each client gets what it missed when it comes
  back (`GET /v1/events`, or the live stream `GET /v1/events/stream`, which tells the Discord bot each event's `channel`). Both give each routed event its `category` (the ids of `discord_routes`), and a `notify` written after outside content has `tainted: true` in its `payload`. The stream moves the cursor as it writes an event, unless the client asks with `?ack=client`: then it moves only when the client calls `POST /v1/events/ack` after showing the event, as the web site, `clara-chat` and the Discord bot do, so an event one of them could not show comes again (it may then be shown twice; the island and the phone do not ask yet). The bot drops an event Discord refuses three times for a reason that will not pass, so that later ones are not held back. A notification and what it reports (a reminder, a task's count, new mail, a run's outcome) are saved together or not at all. Event kinds: `reminder`, `notification`,
  `approval`, `approval_resolved`, `alert`, `alert_resolved` (an alert's problem is over: its `key`, for the web site, which refreshes its alert badge, and for the Discord bot, which deletes the alert's message; no other client is sent it), `server`, `answer_started` (live only, web only), `notifications_read` (live only, web only: something was read), `schedule`, `task`, `update`, `ask` (what a scheduled run says to you: its question, reminder and end for the web site and Discord, and the thread it opens, writes in or removes for Discord alone; and, for Discord alone, a message to answer in `#general`, stage `said`; for a run that delivers to Discord these lines carry `forum` and are written in its forum thread instead). A run that delivers to Discord also tells Discord, with a `notification` of source `automations`, when it starts. An event is kept until every token that listens has read it, never longer than `CLARA_EVENTS_MAX_DAYS`; one with a `category` is kept for all of it. The stream's first `server` event carries `last`, the newest event id at that moment.
- **Answers started elsewhere show on the web:** the start of every answer that is stored (a turn with or without `keep_running`, `POST
  /v1/chat`, a dictation, a Discord message, an automation run, a reminder's announcement, the follow-up after an approval or a sub agent's
  report, a goal) is told on the live stream to the web site only, as `answer_started` with its `conversation`. It is not stored, has id 0,
  is never replayed and is not acknowledged. Incognito conversations and turns that store nothing are not announced. The open page of that
  conversation follows the answer (`GET /v1/conversations/{id}/run`): the question at once, the answer as it is written, its approval cards
  and questions, which the web token answers with the rights it has. A follow-up's `resume` has `hidden: true` and no question. An
  automation run's question and answer are still stored at its end. Without `keep_running` a turn is still its client's: it stops when the
  client leaves, its `tool_requests` are not shown to followers, it takes no message while it waits and nothing gets a 409 because of it;
  `DELETE /v1/conversations/{id}/run` (`?turn=<id>`) stops it, and its client is told (`error`, or a 409 from `POST /v1/chat`). A page
  whose stream breaks reads the conversation again and follows the answer if it goes on.
- **On time:** the due loops sleep until the next due instant (30 s at most); something that fires more than
  `CLARA_LATE_ALERT_SECONDS` (300 s) late raises a `late:` alert.

### Automations on an event: mail, GitHub and school

An automation can wait for something that happens outside. Today that is a new message in the inbox of a connected Gmail mailbox
(`mail.received`), a pull request opened, merged or closed in a GitHub repository you added (`github.pull_request`), a push to
one of its branches (`github.push`) and, at Moodle and Auriga, a quiz that opens or closes, a new activity, a grade and a change of
planning (the six school kinds below) and, in the feeds you follow, a new item (`feed.item`, section 5, « Feeds »). A **kind of event** declares its fields (what a filter may look at), the tools a run may use
when none are listed, the text of a notification, a noun for the sentences and whether what it carries is tainted: a new source
adds a kind and nothing else changes (the engine knows no kind by name).

- **Events.** The mail poll (section 8) finds new messages and stores each as an *event*, once: `(source, key)` is unique,
  so the same message seen twice (a restart, a replay) is one event. An event carries the sender, the subject, a short
  snippet, the mailbox and whether it has attachments, never the body; everything in it was written by someone else. Events
  are kept 30 days (longer while a run still waits for one), runs `CLARA_RETENTION_DAYS`. The events and the runs they plan are
  written in **one transaction** with the place the source had reached: a stop loses nothing and repeats nothing.
- **GitHub.** GitHub cannot call Clara (she is on your tailnet only), so she looks: every `CLARA_GITHUB_POLL_SECONDS` (120),
  at each repository added on the Connections page, and only while an enabled automation waits for that kind. Like the mail poll, the
  first look only notes where things stand (a new automation never replays history), the place is forgotten when none waits, and the
  place moves in the same transaction as the events and the runs they plan. For pull requests the first look notes things as of
  the moment the repository began to be waited for (the later of its being added and an automation's being made, at most 15 minutes back),
  so what happens before the poll gets round to it is not lost; a push cannot be told from before the first look. The Connections
  page says, for each repository, since when its pull requests and pushes are looked for. An answer carries an etag, so
  « nothing changed » costs no rate limit. **A repository that has a webhook is not polled** (see *Event sources*, « GitHub
  webhook »): GitHub tells Clara, and the same two kinds, with the same fields, are made from what it posts (`webhook` is true on the
  repository in `GET /v1/connections`).
  - `github.pull_request` (fields `repo`, `action`, `title`, `author`, `branch`, `base`, `snippet`, `draft`, `from_fork`): a
    pull request **opened**, **merged** or **closed** (a merged one is not also closed), found by comparing the times GitHub
    gives with the time the poll had reached; the most recently updated 300 pull requests are looked at in a poll. The event
    carries the title, the author, both branches, the first 300 characters of the description, the head commit and the address,
    never more.
  - `github.push` (fields `repo`, `branch`, `author`, `message`, `created`, `forced`): the head of each of the first 100 branches
    against the head seen last. The event lists up to 10 of the new commits (the count is always given); `author` and `message`
    are the newest commit's. A new branch is a push only when its commit is not another branch's; a branch rewritten so that its
    old head is no ancestor is `forced`. GitHub does not say when a push was made, so a push is dated from the last look: one
    found after a gap of more than 15 minutes (the server was off) is a backlog for the automation's `catch_up`.
  - **No event is `self_caused`.** The token is yours, so her commits and yours look the same, and an automation sees both. What
    keeps one from answering itself is the gate: the run is tainted, so every change it makes on GitHub (a commit, a branch, a pull
    request, an issue, a merge) asks you first, whatever the mode approves in a normal turn, and the loop turns only as fast as you approve (and at most
    `max_per_hour`). Only a mode whose `(if tainted)` verdict for `github_write` is `approve` lifts this (you set it on the automation,
    tool by tool; the default mode refuses `github_write` in a normal turn and a tainted one).
  - A run reads the rest with `github_read` (its `diff` action shows what a pull request or a commit changes); with no tools
    listed it has `github_read` and `notify` only.
- **School (Moodle and Auriga).** Neither site can call Clara, so she looks, with your own tokens and only to read: every
  `CLARA_SCHOOL_POLL_SECONDS` (900), at each site that is connected and whose sign-in works, and only for the streams an enabled
  automation waits for (a quiz time asks Moodle for the courses in progress and their quizzes; a planning asks Auriga for one
  call). One pass per site, call after call (never several at once), the courses in progress only (30 at most), the whole poll
  stopped after 300 seconds; what it had not finished is tried at the next poll. Like the mail and GitHub polls, the **first look of
  a stream only notes where things stand** (a new automation never replays history, and a course seen for the first time, or a new
  school year, is noted, not announced), the place moves in the same transaction as the events and the runs they plan, and with no
  automation waiting for a stream its place is forgotten (and a site's, when you disconnect it or connect another account). A site
  that is not connected, or whose sign-in lapsed, is skipped without a word: its alert (`moodle`, `auriga`) already tells you, no
  second one is raised, and the poll never signs in again by itself, so the one try the kept Auriga password gets per lapse is not
  spent by it; a refusal that the poll itself meets is marked and alerted as a tool's call would. Any other failure is logged once and
  tried again at the next poll, and a failing site does not stop the other. The place of a stream keeps **no grade and no title of
  a course**, only a hash of each grade line (with the line it belongs to), the ids of the activities seen, the time of the last look at
  the quizzes, and, for the planning, each entry's start, end, room, teachers and title (what an event says as before and after).
  Every event is **tainted** (course names, grade comments and teachers' names are written by other people), so a run it starts is
  tainted from its first word, with the tools of its mode (its read tools are in the School pack: `missing_packs` says when the mode lacks it); reading these sites with the tools
  still does not taint a turn (section 8). The kinds, with their fields (all text) and their read tools (the ones a run reads the event with):
  - `moodle.quiz_opens` and `moodle.quiz_closes` (`course`, `quiz`, `opens`, `closes`; `school_calendar`, `moodle_courses`): a quiz
    opens or closes at a time the site gives in advance, so the event is stored when that time has come and **dated that time**, not
    when the poll saw it; a time that passed during a long gap is an event too, once, found late (a backlog for `catch_up`); one found at the first look after it came is on time, not a backlog. A time
    already past at the first look is not an event. The times are read again at each look, so a quiz that was moved opens at its new
    time; a quiz that left the courses in progress or was deleted before its time is not found.
  - `moodle.activity_added` (`course`, `section`, `name`, `type`; `moodle_files`, `moodle_courses`): a visible activity or file that
    was not in the course at the last look (a label is not one; one a teacher makes visible is one).
  - `moodle.grade_posted` (`course`, `item`, `grade`, `range`; `school_grades`, `moodle_courses`): a grade line that gets a grade or
    whose grade changes, in each course in progress (the totals of a course or a category included); a grade taken away or a
    line with no grade yet is not one. A mark that is not a number (AB) is quoted as it is.
  - `auriga.grade_posted` (`code`, `title`, `value`, `kind`; `school_grades`): a line of « Mes notes (synthèse) » or « Mes notes
    (éval) » of the current school year that appears with a value or whose value changes (`kind` is the type of a mark; for a synthèse
    line, « before RATT » when the value is not the final average yet).
  - `auriga.planning_changed` (`date`, `title`, `change`, `details`; `school_calendar`): in the next 28 days, an entry (found by the
    site's id for it) whose start or end moved (`moved`), whose room (`room`) or teachers (`teachers`) changed, that is new
    (`added`) or that disappeared before it began (`cancelled`); `details` says what, before and after, on one line. A new title
    or unit wording is not a change. A class that moves and changes room at once is two events. An entry that only comes in sight at
    the far end of the 28 days is not new, and an empty answer, or one with entries left out, is not taken for a cancelled week.
  The Automation page says « Nothing to look at » when an automation waits for school events and neither Moodle nor Auriga is
  connected, and « School polling is off » when the setting is `0`.
- **Feeds** (RSS and Atom: a YouTube channel, a blog, a podcast, arXiv): see « Feeds » below. The kind is `feed.item` (fields `feed`,
  `title`, `author`, `link`, `summary`, all text; `web_fetch`, `web_search`), polled every `CLARA_FEEDS_POLL_SECONDS` (1800) only
  while an enabled automation waits for it, one feed at a time.
  The Automation page says « Nothing to look at » when an automation waits for feed items and no feed is followed (« An automation on feed
  items has no feed to look at. Follow one on the Feeds tab. », the link switches to the tab), and « Feed polling is off » when the setting is `0`.
- **Making one.** You write it (`/automations`, `POST /v1/automations`), or Clara does with the **Automations** pack of a chat
  (`automation_create`, `automation_update`, `automation_delete`: the gate asks you first, refuses it unattended and asks again
  after untrusted content whatever the mode approves, so a message cannot make an automation you did not read; an automation's own
  runs never have the pack). Clara gives **one `when` argument**, the tree of the form as JSON, checked by the code the API uses: a
  trigger that is wrong is told to her before you are asked. The request shows the trigger **in words**, on one line (`when: (between
  18:00 and 20:00 (Mon, Tue, Wed, Thu, Fri) and a push where branch matches “^main$”) or at cron “0 9 * * *”`), and, when she changes
  one, `when: before → after`. She does not choose its mode, and has no `tools` or `packs` to give (the mode gives them: 2026-12-02); the request says which mode it follows (`mode: …`: its project's, else the default). An event node has the fields of its kind (mail: `account`, `mailbox`,
  `from`, `from_address`, `subject`, `snippet`, `has_attachment`, `unread`; GitHub: those above); a notification (`notify`) is a
  text with `{from}`, `{subject}`, `{snippet}`, `{mailbox}`… (GitHub: `{repo}`, `{number}`, `{action}`, `{title}`, `{author}`,
  `{branch}`, `{message}`, `{sha}`, `{url}`) and no model, with a default text for each kind (an instant: the text itself, else the
  name). Mail from Clara's own account is left out unless `include_self` (which does nothing for GitHub); a sender's `From` can be
  forged, so a sender filter is a convenience, not a proof.
- **A run from an event** is an unattended turn in a conversation of its own (by default), which belongs to the automation: the
  web history lists the conversations of an automation as a group under its name only when you switch its `in_history` on (it
  starts off). The automation may also name a **project**, whose files and instructions are then context for every run. It is
  **tainted from its first word**, and its conversation stays tainted for good (your answer and later turns there too); the
  conversation's title is the automation's name and the event's kind and number (`Invoices — mail.received #12`), never a
  subject or a title someone else wrote. Every outside write (a send, a GitHub change, a Drive change) asks whatever the mode approves in a
  normal turn, and approvals are pushed to you, never waited for. Its tools are the ones above; an automation learns from its runs only
  with `remember` in its tools (section 4). A run whose tools name a mail tool gets the Mail pack for that run, and one that names a
  GitHub tool gets the GitHub pack. The event reaches the model after your prompt, inside an `<event>` tag as JSON with `<` and
  `>` escaped, with a line saying it is data. To let one send, list `mail_send` in its tools **and** give the automation a mode that
  approves it; the run is tainted, so each send still asks unless that mode's `(if tainted)` verdict says `approve`. Several events
  taken together (a digest) are listed up to 25.
- **Backlog.** Mail that arrived while Clara was off is found (oldest first, section 8) and handled by `catch_up`, for events
  found more than 15 minutes after they happened. **Pace:** see the runs above; turning an automation off drops what waited.
- **The mail poll** looks only while a listener exists (notifications on, or an enabled automation that waits for mail); with none it
  forgets its place, so the first look after one appears starts from now and never replays old mail. An automation made today sees
  mail from now on.
- **The reader and mail events.** While the quarantined reader is on (`reader`), a run that a mail started is not told what the
  sender wrote: the event carries the sender's address (if it looks like one), the account, the message and thread ids, the flags
  and a gist of 160 characters the reader wrote from the name, the subject and the preview, with `addressed_to_ai` when the mail
  speaks to an AI. If the reader cannot read the mails, the gist is left out and the run is told it was withheld. GitHub events
  are shown as they were (the run is tainted). Notifications are not changed: they are for you, not for a model. The *Test*
  dry run still shows the event as it is.
- **Looking.** `POST /v1/automations/{automation_id}/test` and `/automations test` show, for a stored event, a sample, the latest
  event of a kind it waits for, or a moment (`at`, an instant), whether the trigger holds **branch by branch and why**, the exact
  message Clara would get, its `mode` and that mode's `packs`, and whether the run would be tainted, without running anything. The runs
  are recorded (section above) and tell you how they ended with a `schedule` event.

### Event sources: programs of yours that tell Clara something happened

A script, a home-automation hub or another machine of yours can start automations by calling Clara. Each is an **event source**, a
record you make (`POST /v1/event-sources`, or **New source** on the *Event sources* tab, below): a **name**, which is also the slug of its kind (`custom.<name>`:
lower-case letters, digits and `-`, 30 at most; `Front door` is `custom.front-door`, and a name cannot be changed), the **fields** an
event of it may carry (`text` or `bool`, at most 12, named like `state`, never `key`, `title`, `actor`, `data` or `occurred_at`), how
it **proves itself** (`bearer`: a secret; `github_hmac`: GitHub's signature, below) and whether it is **trusted**. 50 sources at
most. Making one gives its **address**, `/v1/events/<id>` (the id is `k` and 32 random hex characters: 128 bits), and its **secret**
(`evt_` and 43 characters), shown once. The secret is held only in the encrypted store, under `event_source_<id>`: not in the table, not in
`.env`, not in any listing (the Admin page, `/secrets` and `clara secrets list` leave these names out, and the Admin page and `/secrets
unset` refuse them: revoke the source instead). It works on its own address and nowhere else, and no API token works there.

- **The call.** `POST /v1/events/<id>` with `Authorization: Bearer <secret>`, `Content-Type: application/json` and a body of at most
  64 KB: `{"key"?, "title"?, "occurred_at"?, "actor"?, "data": {the declared fields}}`. One shape only: a field left out of `data` is
  empty, a field that is not declared or a name outside those five is a 422, a `bool` field must be `true` or `false`, a `text`
  field must be text and is cut to 2,000 characters, `title` to 300, `actor` to 200, `key` is 1 to 200 characters. `occurred_at` is
  an ISO date and time (default: now) and may not be more than a day ahead. Without a `title` the event is called by the source's
  name and its first text field that has a value (`door: open`), which is also the default text of a notification. An event is stored **once** by
  `(source, key)`: with no `key` the key is a hash of the body, so send a `key` (or an `occurred_at`) when the same data may happen
  twice. A new event is answered `202 {"id": <event id>}` once it is stored (the automations are matched in the same step); a repeat is
  `200 {"duplicate": true}` and starts nothing.
- **What an outsider can make it do.** An **address nobody was given is a plain 404**: no secret is read, nothing is counted, no
  state is made, no log line is written and no alert raised (the id has 128 bits, and the traffic log writes the route as
  `/v1/events/{id}`). A **wrong or missing secret** is `401 Not authorized.` with no detail, counted against **that source** (never
  against an address; `failures` and `last_failure_at` are kept for the page), and **10 in a minute make that source answer 429 for
  a minute**, even with the right secret and with no other source or token affected. The secret is compared in constant time. The
  middleware lets this one path through with no API token (`POST` only, the id's exact shape) and the handler checks the secret;
  `POST /v1/events/ack` and every other route still need a token. A body over **64 KB is a 413** (the length declared, or the
  bytes counted when none is), anything but `application/json` a 415, a body that is not JSON a 400, a source takes **60 events a
  minute** (429 beyond), **no more than 1,000 events waiting** for a run of an automation (429 until they are handled), and **no more
  than 5,000 events kept**: past that the oldest that no queued or running run holds are deleted as the new one is stored, and the
  key of a deleted event can be sent again as a new event. Reached on the main listener, inside the tailnet (it needs the secret),
  or, when `CLARA_EVENTS=on`, on **the events door** below, which serves this route and nothing else.
- **The kind.** A source's kind exists while its record does: its fields are what a filter looks at, it has **no read tools** (a run it
  starts has `notify` alone unless the automation lists tools: never more than the trigger that fired), its noun is `an event of “<name>”`
  and its notification text is the title. The `when` of an automation (the API, `/automations`, Clara's tools) accepts `custom.<name>` for
  a source that exists and refuses one that does not. **Revoking** a source deletes its record, its secret and the events no run
  waits for, and touches no other source and no token; an automation that waited for it stays and never fires, and says so (`when_words`:
  « a source that was revoked », `missing_kinds`). A new source with the same name takes such automations up again. Clara has **no tool**
  to make, change, rotate or revoke a source; `automation_list` names the sources that exist with their fields, so she can choose one.
- **Trusted.** What the body says was written by whoever holds the secret. The events of a source that is not **trusted** are shown as
  they were inside the untrusted `<event>` block and taint the run from its first word, as GitHub events do (the `(if tainted)` verdicts
  apply, approvals are pushed, nothing is waited for). A **trusted** source's events do not taint the run: for a program whose output
  you write yourself. Only a token that may answer every request (scope `all`) makes a source, ticks that box, changes a secret or revokes
  one; the flag is possible only for a source whose proof is a bearer secret (a source made for the GitHub adapter, a feed or school
  events can never be trusted: the table refuses it too). Taking trust back, or revoking the source, taints what still waits.
- **Local callers.** The same route reached on the main listener, inside the tailnet, is one (it needs the secret). `clara event fire
  <source> [field=value ...] [--key K] [--title T] [--actor A]` (on your machine, with the token file the other clients read, `--url`,
  `--token-file`) and `/sources fire <source> [field=value ...]` fire an event with **your API token** instead, through
  `POST /v1/event-sources/{source}/fire`, which stores and handles it exactly like the public route; each fire is a new event unless
  you give `--key`. Any token may fire an event of a source that is not trusted; **for a trusted source the token must be able to answer
  every request (scope `all`)**, because its run is not tainted: a script or the Discord bot gets a 403 (or `Error:` in the console). `/sources [list]` lists the sources.
- **Looking.** `GET /v1/event-sources` lists the sources (id, name, kind, fields, proof, trusted, whether it can be, address, events,
  waiting, wrong secrets, last event and last wrong secret; never a secret) and `GET /v1/event-sources/{source}/events` the latest
  events of one, so the *Test* dry run of an automation (`POST /v1/automations/{automation_id}/test`) works on a stored event of a source
  like any other. Making, trusting, rotating and revoking leave a line in the audit log (names only).
- **The page.** The **Event sources** tab of the Automation page (`#/automation?tab=sources`) has a card per source: its name, its kind
  (`custom.<name>`), its **address as a full URL** (the origin of the page and `/v1/events/<id>`, with **Copy**), « Bearer secret, kept
  encrypted (shown only when made) », its fields (`state (text)`, `open (yes/no)`), when its last event came, how many events it keeps
  and how many wait for a run, and a note when wrong secrets were counted. Each card has a **Trusted** box in the warning colours
  (« Trusted: its events do not taint a run. Tick only for what you write yourself. Needs a token that may answer everything. »;
  disabled for a token without scope `all` and for a source that can never be trusted; ticking asks first and repeats the warning,
  unticking does not), and the buttons **Send a test event**, **Latest events**, **New secret** and **Revoke** (the last two ask first
  and say what stops at once). **New source** takes a name, whose kind it shows as you type, and the fields (a name and *text* or
  *yes/no* each; the pattern, 12 at most, the names of the event itself and a name used twice are refused on the spot, as the server
  does); there is no trusted option there. **The address and the secret of a new source, or of a new secret, are shown once**, in a
  panel that stays until you press **I have copied them**, with a `curl` example made from the real address, the fields and the
  placeholder `<secret>`: the secret is in no second place, and it is dropped from the page when the panel is closed, when you leave the
  tab or the page, or when the source is revoked. **Send a test event** asks a value for each field (text, or yes/no) and an optional
  title, and sends `POST /v1/event-sources/{source}/fire` with a key of its own each time: **it is a real event** (stored, matched, and
  any automation that waits for the source may start a run, as the dialog says), not the dry run of an automation's *Test*; it answers
  with the event's id or « stored before », and shows the server's 403 for a trusted source and a token without scope `all`.
  **Latest events** lists the latest 20 of a source, with a note that their text was written by the sender. A token without scope `all`
  can look and send a test event to a source that is not trusted; **New source**, **New secret**, **Revoke** and the box are disabled for
  it, with a line that says why.
- **The page, for a GitHub webhook and the door.** *New source* starts with a **choice of what sends the events**: **A program of mine** (the
  form above) or **A GitHub repository (webhook)**. The GitHub form is one field, **Repository (owner/name)**, checked on the spot with the
  server's pattern (letters, digits, `-`, `_`, `.`, one slash, 100 characters each side) and against the repositories that have a webhook
  already (without case); it suggests the repositories of the Connections page that have none; it has no field rows and no trusted option
  (« A GitHub source is never trusted »), and it makes `POST /v1/event-sources` with `kind` `github` and the `repo`, nothing else.
  **The panel shown once** for a GitHub source has the **Payload URL** (the `public_url`, with **Copy**; when the door is not public, a
  warning in the warning colours says GitHub cannot reach it yet and to turn the door on first, and shows the local address for reference,
  with no Copy), the **Secret** (once, with **Copy**: it is in no other place) and the steps for the repository's *Settings, Webhooks, Add
  webhook* (**Payload URL**, **Content type** `application/json`, **Secret**, *Let me select individual events*, **Pushes** and **Pull
  requests**, **Active**), with the notes that **a push larger than 64 KB is refused by the door and lost, as the poll of the repository
  is off while the webhook exists**, and that GitHub's *ping* should show a green tick. A new secret for a GitHub source shows the secret
  and where to paste it (the webhook's *Update webhook*), nothing else. **The card of a GitHub source** has a *GitHub* tag and the
  repository, the kinds it produces (`github.push`, `github.pull_request`), its **public URL** (with Copy; the local address and the same
  warning when the door is not public), « Signed with GitHub's HMAC (X-Hub-Signature-256) », the last event, the counts, wrong signatures
  counted, **Latest events**, **New secret** and **Revoke** (which says that the poll of the repository resumes); it has **no Trusted box
  and no Send a test event** button (one muted line says to use *Redeliver* in the webhook's settings). **The status line of the events
  door** is at the top of the tab, read from `GET /v1/admin/status` (`events_door`) when the tab opens: « Events door: off » (muted),
  « Events door: on, answering on 127.0.0.1 only, not public » with the reason (warning colours; « on, not answering » when the listener
  is down) or « Events door: public at » the address (ok colours), and, unless it is public, a fold **How to turn it on** (`funnel` in the
  `nodeAttrs` of the tailnet policy, `CLARA_EVENTS=on`, restart; the details are in `docs/OPERATIONS.md`). **Nothing on the page turns the
  door on or off**: it is a settings file. If the status cannot be read the line is left out, with no error.
- **GitHub webhook.** `POST /v1/event-sources` with `{"kind": "github", "repo": "owner/name"}` (and an optional `name`, `github-<owner>-<name>`
  by default) makes the source of one repository's webhook: proof `github_hmac`, **no fields and no kind of its own** (its events are
  `github.push` and `github.pull_request`, tainted, written by strangers), and **never trusted** (the code, the `PATCH` route and the
  table all refuse it). One webhook source per repository, whatever the case of its name. The answer has the `address`, the
  `public_url` (the door's address when it is published, else `null`) and the `secret`, shown once: you paste the address as the
  **Payload URL**, the secret as the **Secret** and `application/json` as the **Content type** in the repository's webhook settings
  (Settings, Webhooks), and choose **Pushes** and **Pull requests** (the poll of that repository is off while the webhook exists, so
  an event left out there is lost). GitHub signs the **raw body** with the secret: `X-Hub-Signature-256: sha256=<hex>`, which is checked
  in constant time, before anything is read from the body, in either case of hex. A wrong, missing or malformed signature is `401 Not
  authorized.` with no detail and counts against **that source** like a wrong bearer secret (10 in a minute: that source answers 429 for
  a minute); what you sent is asked after who you are (415 for another content type, 422, 400). Then `X-GitHub-Event`:
  `ping` is `200 {"pong": true}` (a ping of another repository is a 422) and stores nothing; `push` is `github.push` and
  `pull_request` is `github.pull_request`, **with the same fields, title and text as the poll's**, so one automation works with either
  (only `source` differs: `github-webhook:<owner/name>` against `github`); a pull request is told when it is `opened`, `closed` or
  merged (`closed` with `merged`), and a push of a branch is told, but not a tag, a deleted branch, a new branch with nothing new,
  nor an action the poll would not report (`edited`, `synchronize`, `labeled`, `reopened`…): any of these, and any other event
  (`issues`, `star`, `workflow_run`…), is `202 {"ignored": "<event>"}` with nothing stored. **The delivery id (`X-GitHub-Delivery`) is the
  key**: GitHub's *Redeliver* is `200 {"duplicate": true}` and starts nothing, a new delivery of the same push is a new event. A
  delivery for another repository than the source's is a `422` and stores nothing (the case of the name does not matter). `202 {"id"}`
  is sent once the event is stored and its runs planned, before anything runs (the loops start them): well within GitHub's 10 seconds.
  **The body is limited to 64 KB: a push big enough to pass that (GitHub sends up to 25 MB, about fifty commits with their file lists
  do) is a `413`, shown red in the webhook's deliveries, and is not told to Clara.** Nothing can be fired at a GitHub source from here
  (`POST /v1/event-sources/{source}/fire` and `/sources fire` answer 422). Revoking it deletes its events no run waits for and its
  secret, and **the poll of the repository resumes** from that moment (what the webhook had told is not found again).
- **The events door** (`CLARA_EVENTS`, off by default). With `CLARA_EVENTS=on`, Clara starts a **second listener**, on `127.0.0.1`
  only (`CLARA_EVENTS_LOCAL_PORT`, 8766; a start-up error that names the port when it is taken or equals `CLARA_PORT`), in the same
  process, event loop and `Services` as the main one, once the main server is up and until it stops (the stop is the same drain: the
  route answers 503 while Clara stops). It serves `POST /v1/events/<source id>` and **nothing else**: no other `/v1` route, no web
  site, no console, no `/health`, no docs, no OpenAPI file, no static file; every other path is a bare `404` and every other method on
  the route a bare `405` (`Allow: POST`), with no body and no header that says what answers (no `Server`, no cookie, no JSON), whether
  or not the id exists. It reads no token and no cookie (an API token sent to it is a wrong secret) and **no forwarded header**; the route
  is the one of the main listener, the same code, answers and limits: 64 KB a body (refused from the declared length before a byte is
  read, otherwise by counting), 60 events a minute, 1,000 waiting, 5,000 kept, and wrong proofs counted **per source id**. It writes no
  traffic-log line. Its own limits: 64 connections or requests at once (a 503 beyond), idle connections kept 2 seconds, request headers
  of 16 KB, no access log, no `Server` header, no WebSocket, and **a deadline of 15 seconds per request** from the connection (or the
  last answer) to its answer, after which the connection is dropped, so a client that sends nothing, or a byte at a time, cannot hold
  it. With `CLARA_TAILSCALE=serve`, **Clara publishes it herself**: `tailscale funnel --bg --https=<CLARA_EVENTS_PORT>
  http://127.0.0.1:<CLARA_EVENTS_LOCAL_PORT>` once the listener is up (`CLARA_EVENTS_PORT`: 8443 or 10000, never the port
  `tailscale serve` uses for Clara), checks it every minute with the rest, and on stop removes **only that mapping**
  (`tailscale funnel --https=<port> off`: never `tailscale funnel reset`, never another port's mapping). It needs `funnel` in the
  `nodeAttrs` of your tailnet policy and HTTPS enabled; when Tailscale refuses she raises the `events` alert and the listener stays
  on `127.0.0.1` only (nothing reaches it from outside). With `CLARA_TAILSCALE=off` nothing is published, and the status says so.
  **The Funnel guard changes, it does not go** (section 12, « Network »). `GET /v1/admin/status` has `events_door`: `on`, `local_port`,
  `public_port`, `listening`, `published`, `url` (the public address, when published) and `problem` (why it is not); `/status` and
  `clara doctor` say the same. Who may reach it: whoever has a source's address **and** its secret or signature; an address nobody
  was given costs nothing. The header Funnel sends for the caller's address has not been checked on a real Funnel, which is why
  nothing here counts per address.
- **Not built yet:** a longer retention of the events of a source than the 30 days every event has (and at most 5,000 of them), and a
  check of the door on a real Funnel (`docs/OPERATIONS.md`, « The events door »).

### Feeds: what a channel, a blog or a podcast publishes

An automation can start from a **new item of a feed** (RSS 2.0, RSS 1.0 or Atom): a YouTube channel
(`youtube.com/feeds/videos.xml?channel_id=…`), a blog, a podcast, arXiv. Not GitHub, which has its own kinds. A feed is a record you
add (table `feeds`): the address of the feed itself, the title it had when you added it, when, the place the watcher had reached (the
ETag and Last-Modified the site answered and the hashes of the keys of the latest 400 items seen, kept only while an automation waits),
the time of the last look, the last error (fixed words, never a site's text) and how many items it made today. **50 feeds at most**
(the constant `MAX_FEEDS`, not a setting: the 51st is refused with a 409, as a feed you follow already is).

- **Adding one.** You paste the address of the feed itself, or of a page (a YouTube channel, a blog): Clara finds the feed **once,
  when you add it**, and keeps its address (she never looks for it again). She tries, in this order: the feed itself, if the address
  is one; the page's `<link rel="alternate" type="application/rss+xml">` or `application/atom+xml` (the first three it names are tried,
  and the first that reads as a feed wins); for a YouTube channel, `/channel/UC…` builds `https://www.youtube.com/feeds/videos.xml?channel_id=UC…`
  with no page read, and `/@handle`, `/c/…`, `/user/…` are read and the channel id found in their `<link>` or metadata (the id is
  believed only on youtube.com, and only in the form `UC` and 22 characters); and **only if the page names no feed**, six well-known
  paths of its site (`/feed`, `/rss`, `/rss.xml`, `/atom.xml`, `/feed.xml`, `/index.xml`). No other address is guessed. **Before you
  confirm, `POST /v1/feeds/find` shows the feed's title and its latest five items** and stores nothing; `POST /v1/feeds` looks again
  and stores the feed (the first look of the first poll only notes where the feed stands: no event, however many items it holds).
- **The same guard as `web_fetch`.** Every address asked, the one you paste, each redirect, every feed address a page names and each
  well-known path, goes through the guard of section 8: public addresses only (no loopback, private, link-local or tailnet address; a name is
  resolved and every address it has must be public; the connection goes to the address that was checked), at most five redirects, each
  checked again, a login in an address refused. On top: at most 2 MB read from an address (a feed that is larger is refused, not cut), 15
  seconds for one address and 40 for the whole search for a feed. A page may name 10,000 links: only its first 100 `<link>` tags are
  read and the first three feed addresses tried; a feed link to `localhost` or to a private address is no feed.
- **What is read from a feed.** RSS 2.0, RSS 1.0 (RDF) and Atom (a YouTube feed's description is read from `media:group`). The XML is read
  by `expat` with **no entity expanded**: a document with a DOCTYPE of any kind (a billion-laughs document, an external entity, an old RSS
  0.91 header) is refused as soon as the parser meets it, one with more than 100,000 elements or more than 20 levels is refused, and so
  is one that is not well-formed XML (nothing is repaired: an undefined entity such as `&nbsp;` makes a feed unreadable). JSON Feed is
  not read. 200 items at most are looked at. An item is cut: a title to 300 characters, an author to 200, a link to 500 (and only
  `http` or `https`; a longer one is dropped, not cut), a summary to 2,000 after its markup is dropped (the cleaner of mail:
  no hidden characters). **Nothing in a feed is ever fetched**: an enclosure, an image and a link are text. An item is told apart by its
  guid, else its link, else a hash of its title and date, so an edited title is not a new item.
- **Polling.** Every `CLARA_FEEDS_POLL_SECONDS` (`0` never; 60 at least), **only while an enabled automation waits for `feed.item`**; with
  none, no feed is asked and no place is kept. One feed at a time, never in parallel, the one looked at longest ago first, one second
  between two, the whole poll stopped after 600 seconds (what was not reached is looked at first at the next poll). Each feed is asked
  again with **`If-None-Match` (its ETag) and `If-Modified-Since`**: a 304 costs nothing and changes nothing but the time of the look. The
  **first look only notes where the feed stands** (the keys of the items it holds): no event, and a feed that was not waited for while
  you were away starts afresh. An item whose key was not seen is an event, **dated the item's own date when that is sane** (not in the
  future; else the time of the look) and **not older than the first look** (an hour of grace, since sites publish late: an old item that
  came back into the feed is noted as seen, not announced). **At most 20 events from one feed in a poll** (the newest; the others are noted as
  seen and said in the log). The event's key is `feed:<feed id>:<hash of the item's key>`, so a replay is one event. The place moves in the
  same transaction as the events and the runs they plan. An item found within an interval and an hour after its date is on time; one found
  later (the server was off) is a backlog for the automation's `catch_up`. A feed that fails says why in `last_error`, in fixed words
  (« The site answered HTTP 500. », « The address is not a public one. », « It is not a feed (RSS or Atom). », « The feed is too large. »…), is
  logged once per distinct message and tried again at the next poll. **After many failures nothing special happens**: no alert; the error
  stays on the feed.
- **The kind.** `feed.item`, fields `feed` (the title it had when you added it), `title`, `author`, `link` and `summary`, all text, all
  written by the feed's publisher. The notification text is `{feed}: {title}`. It is **tainted**: a run it starts is tainted from its first
  word, shown inside the untrusted `<event>` block like a GitHub event, and has only `notify` and the kind's read tools, `web_fetch` and
  `web_search`, unless the automation lists more. What an item says **does not go through the quarantined reader** (as GitHub text does not);
  a run reads the item's page only through `web_fetch`, which does. A source of events can never make a feed trusted.
- **The routes.** `GET /v1/feeds` (any token), `POST /v1/feeds/find`, `POST /v1/feeds` and `DELETE /v1/feeds/{feed_id}` (a token with the
  approval scope `all`, as for a mode: a script and the Discord bot may only list, since the server fetches the address you give).
- **From a chat.** With the Automations pack on, Clara may propose a feed (« follow this channel ») with **`feed_follow`**: the request (class
  `feed_follow`) shows the feed she found, its address and its **latest five titles**, each on a line of its own, in quotes, cut, with
  nothing that could close the quotation (the same rule as a mail's subject), so a page cannot make her follow something you did not
  see. The class asks in the default mode, **also after untrusted content, and a default never approves it** (a mode you make may);
  a local-only conversation refuses it (it leaves the machine); a booked call cannot do it, and a run is never offered the pack. Looking is a fetch,
  so it is made only where `web_fetch` of that address would run with no card in that conversation: in a turn that read untrusted
  content, an address nobody gave is not looked at, and Clara is told to ask you for it. When you allow it, the feed is found again and
  added exactly as the page adds it, and **only if it is the feed the request showed**. The card shows the summary as it is, a line at a time
  (`Follow the feed "<title>" [<address>]`, `Its latest items:`, then ` - "<title>" [<date>]`), and never offers « Approve all next »: each feed is read.
  The tool line in the chat reads « Followed a feed » with the address.
  Clara has no tool to remove a feed or to list yours.
- **The page.** The **Feeds** tab of the Automation page (`#/automation?tab=feeds`) has **one input and a Find button** (« Paste the address of a
  feed, or of a page (a YouTube channel, a blog) »): Find calls `POST /v1/feeds/find`, shows progress while it runs, and shows under the input
  the server's fixed sentence when no feed is found (« No feed was found at this address. », « The address is not a public one. »…).
  **Nothing is stored by Find: a preview card** shows the feed's title, its **real address** (« Found at » when it is not the address you pasted,
  « Address » when it is), its latest items (each title as plain text with its date: « 5 min ago » within a week, else the day, else « no date ») and
  **Follow** and **Cancel**. **Follow** sends the **address the feed was found at** (`feed_url`, not what was pasted) to `POST /v1/feeds`; the card goes,
  the list refreshes and a toast says « Following <title> »; a 409 (« You follow this feed already. », « At most 50 feeds: remove one first. ») is
  shown on the card. **Followed (N of 50)** lists each feed with its title, its address (cut in the middle when long, the whole one as its
  `title`, wrapping on a phone), « checked 12 min ago » or « not checked yet » (the exact time as its `title`), « N new today », « waits for an
  automation » when none waits for it (a feed is read only while one does), the fixed words of its last error as a warning line, and **Remove**
  (a question first: « Automations that wait for feed items stay; this feed stops being read. »). An invitation shows with no feed, a line when
  `CLARA_FEEDS_POLL_SECONDS` is `0`, and a note that the Shorts of a channel cannot be told apart. **Everything a feed wrote (its title, its items) is
  shown as plain text**, never as a link or as markup. A token without the approval scope `all` can read the list but not use Find, Follow or
  Remove (the input and the buttons are disabled with a line saying why; a 403 says « This token may not add feeds. »).
- **Limits.** The Shorts of a channel are in its feed and cannot be told apart reliably. A search by name, an OPML file and a YouTube
  subscription import are not built. YouTube may answer a channel page from some servers with a consent page and no channel id: then paste the
  `/channel/UC…` address. A compressed answer is expanded by the HTTP client a network chunk at a time before the 2 MB cap is counted (as
  for `web_fetch`). Not tried against a real site: only stand-ins.

## 6. Knowledge

- **Projects:** a set of files a conversation works with: uploads (files, and `.zip` archives whose text files are
  kept; other archive types are skipped; 90 MB per upload, 1,000 files), GitHub repository snapshots (synced on demand), instructions and a description. A small
  project goes whole into the prompt (`CLARA_PROJECT_INLINE_PERCENT`, `CLARA_PROJECT_INLINE_TOKENS`); a bigger one is
  read with tools. Limits: `CLARA_PROJECT_MAX_CHARS` (20 million characters), `CLARA_PROJECT_MAX_FILES` (5,000).
  Archives are read in memory, never unpacked to disk: `..` and links are refused, nested archives skipped, a file
  over 30 MB is not read, and one archive may unpack to 600 MB at most. A synced repository's files are outside content, as
  `github_read`'s results are: the conversation is tainted when a read or a search returns their text, and from its first
  turn when the project goes whole into the prompt. Uploaded files and file names alone do not taint.
- **Files sent in a conversation:** kept with the conversation (20 per conversation) and readable later by number.
- **A folder on your computer (web chat, Chromium browsers):** the **+** menu's *Folder on this computer* lets the browser open one folder (its picker, one per conversation, with a budget you can set; default `folder_budget`, at most `folder_budget_max`). Clara walks it with `folder_list`, `folder_find`, `folder_grep` and `folder_read`; the server never reads your disk, the browser answers each call. Read-only, conversations only (never a reminder, task or automation). Hidden files (a name starting with a dot, in the file's own name or in any folder above it) and files ignored by a `.gitignore` are listed, but reading one asks, and its card can say *Allow for this conversation* (there is no *Allow always*: nothing written once may reach every folder opened later); search skips them unless asked, and a search that starts inside a hidden folder asks like one with `include_hidden`. A name pattern is matched without a regular expression, and a regular expression of `folder_grep` runs in a worker that is ended after 2 seconds, so a pattern that never finishes cannot freeze the tab. Reads count against the budget, and so do the matches a search returns (a listing does not); what is read stays in the conversation under the usual rule (the last five tool results). The grant ends when the tab closes or the conversation changes. Chat-only rules: the tab stays open during a walk, and a file's name is never sent to Discord (its approval is not published, and `GET /v1/approvals` and the answer route show it to web tokens only). Decision: DECISIONS.md, « Folders on your computer ».
- **Notes:** Clara's notes are Markdown files in the workspace folder `notes/` (with its git history and undo).
- **Second brain (Obsidian vault):** a git clone of your vault (`CLARA_VAULT_PATH`). It is closed by default: the model
  sees a one-line mention and calls `open_second_brain` when your notes matter, which opens eight tools for that
  conversation. Search is FTS5 over titles and text. Moving a note updates every `[[link]]` to it (bare links stay
  bare). Deleted notes go to `.trash/`. The daily note follows the vault's own settings (`_clara/schema.json`: `daily.folder` and `daily.format`, or the Clara vault's `types.daily.folder` with `daily_format` such as `YYYY/YYYY-MM-DD`); a new one is made from `_templates/daily.md`, and a line added to today's note goes under its `## Log`.
  Each change Clara makes in a conversation is a commit that ends with the line `Conversation: <id>` (as the workspace's do), which is how the side panel lists the notes a conversation created or edited; notes written before that line existed are not listed.
  Changes are committed and pushed (`CLARA_VAULT_PUSH`) a few seconds after the last one (never force-pushed; the
  token travels as an HTTP header, never in the URL); the vault is pulled every `CLARA_VAULT_PULL_SECONDS` (30). A
  failed push raises the `vault_push` alert.
- **Daily notes:** a block of a day's daily note sits between `<!-- clara:<name> -->` and `<!-- /clara:<name> -->` under its own
  `## ` heading; `vault_daily_block` writes it (the note is made from `_templates/daily.md` when it does not exist), and
  writing it again replaces that block and nothing else, so what you wrote in the note is never touched. `[[Links]]`
  are kept only for notes that exist (rewritten to the note's name). `daily_notes` reads a week or a month back.
- **A day read back (the packs' tools):** `day_conversations` gives the conversations with a message that day (normal,
  project and automation ones, with the stored summary and last exchanges for those begun earlier, the clients used and
  the vault notes used; over `CLARA_DAY_DIGEST_CHARS` (60,000, and at most a fifth of the model's window) the longest are
  summarised by the side-jobs model, or cut shorter if it fails); `read_conversation` gives one in full, a page at a time;
  `day_activity` the tasks done and the open ones that may be done, reminders that fired, automation runs and what Clara
  did through the gate. **Who may read what:** an incognito conversation is never read; a local-only one only from a
  local-only conversation; what a conversation nobody may read made (a task, a note, a file, a reminder that fired) stays out too, and so does a run of a local-only automation. With no date,
  a tool means the day of the automation run it is in (the local date of the moment the run was due), else today.
- **Files of a day without their content:** `files_created` lists them, one short line each (reference, what happened,
  when, who, lines added and removed, size, a few words of what it is), at most 60 at a time: the workspace and the vault
  (from their git history; the vault's include yours, made through Obsidian), the Drive files Clara created, and the
  files you sent. `read_created_file` reads one by its reference when Clara needs it, whole or (`mode=diff`) as that
  day's diff only, a page at a time. With this pack on, `present` also accepts any file of the workspace, not only those
  Clara wrote in the conversation.
- **Forms:** two tools; `qcm` is for the web chat only and is in the **QCM** pack (off until switched on, see Special tools), `ask` is there in a chat that can wait. `qcm` creates a quiz (single choice, multiple choice, free text; 20
  questions, 10 options each, LaTeX allowed, an optional key that marks each answer, a hint and an explanation per
  question) that opens in the side panel and is answered **one question at a time**: each answered question reaches
  Clara as a message of its own (`[QCM answer …]`, with what the key says) and she corrects it at once; a skipped
  question sends nothing; when the last one is answered or skipped, one line gives her the final score (once per
  attempt); **Retry** starts a new attempt. The progress is kept on the server (`quiz_attempts`, `quiz_answers`), so a
  reload or another device shows it. `ask` with `questions` asks you 1 to 4 questions while she works (a short header, 2 to 4
  options with a description, one or several choices; you can always write your own answer, "Other"): the questions
  replace the box you write in and the turn waits (`CLARA_APPROVAL_WAIT`) for your answers, which are the result of
  the call; dismissing them tells her you declined, and no answer in time withdraws them. `ask` is offered
  to the web chat and to a `script` token that may answer approvals (`approvals` all or safe: the desktop island and
  the phone app), and those clients also see the questions waiting in any other chat and answer them (the first
  answer settles it, the others get a 409); it is not offered to the terminal, Discord, a script token with
  `approvals` none or an unattended run (an automation's run with the *Ask you* pack has it too: it sends the question
  and stops), and `qcm` only to the web chat.
- **A question with an action:** `ask` with `action: {tool, arguments}` (and no `questions`) is an approval request: the
  call is frozen, checked by the gate (one the mode refuses or the floor blocks is not made), and run once if you accept
  it. Only a tool offered in that turn, never `ask`, `qcm`, a tool of the client or of your computer, or one a booked call
  cannot run; arguments of at most 24,000 characters. It expires like any request (`CLARA_APPROVAL_EXPIRE`), and a yes after
  that does nothing; an expiry nobody waited for wakes Clara so she is told. Discord and the apps show it as an ordinary
  request (without the message), with their usual rights. A run cannot `finish_run` while it waits, and closing the run
  withdraws it.

## 7. Workspace and scripts

The workspace (`CLARA_WORKSPACE`, default `/var/lib/clara/workspace`) is the only place Clara writes or runs anything
on the machine. It is a git repository: every change by a tool is one commit (tool, summary, turn id), changes a
script makes are one commit after the run, and any commit can be undone (`/undo`, the Workspace view of the Library page, `/v1/workspace/undo`).

- **Paths:** joined to the root and resolved; absolute paths, `..`, symlinks and anything under `.git` are refused;
  files are opened without following links, and only regular files are opened (a named pipe or socket a script left
  behind is refused, never waited for). 400 characters per path.
- **Limits:** `CLARA_WORKSPACE_MAX_SIZE` (5 GB) and `CLARA_WORKSPACE_MAX_FILE` (100 MB); a file bigger than that
  (a script can write one) is not read. `ws_edit` leaves bytes that are not UTF-8 as they were; the web editor does not
  open such a file (download only).
- **Git:** every git command on the workspace runs with `core.fsmonitor=false` and submodules ignored, and before each
  commit every nested `.git` is removed and no gitlink is kept in the index, so a repository a script plants inside it
  cannot make the host's git run a command (a cloned repository is committed as plain files, without its history).
- **Scripts (`ws_run`):** one rootless Podman container per run, removed afterwards: no network (`--network=none`;
  with `network=true`, Podman's user-mode network, and the gate asks), read-only root, all capabilities dropped,
  `no-new-privileges`, your user mapped in (`keep-id`), `--pids-limit`, memory and CPU limits, a wall-clock timeout,
  an empty tmpfs over `.git`, no host proxy variables, an **empty environment**. Only the workspace is mounted, read-write;
  with `skill` (the name of a skill Clara may run, see *Skills*) the files of that skill are also mounted, read-only and not
  executable, at `/skill`, for that run alone.
- **Script limits:** `CLARA_RUN_TIMEOUT` (120 s; `CLARA_RUN_MAX_TIMEOUT` 900 s), `CLARA_RUN_MEMORY` (1g),
  `CLARA_RUN_CPUS` (2), `CLARA_RUN_PIDS` (256), `CLARA_RUN_SLOTS` (2 at once, apart from the model slots). The model
  gets the exit code and the first `CLARA_RUN_OUTPUT` (64 KB) of output; the full log (10 MB at most) is kept. With the network
  and the reader on, that output is read by the quarantined reader and the model gets its report (none if it fails).
- **Image:** `CLARA_SANDBOX_IMAGE`, or the image a release pins by digest (Python 3.12 with numpy, pandas, matplotlib,
  requests, and common command-line tools).
- **Where a file comes from:** a file that arrived from outside (an email attachment saved by `mail_attachment_save`; what a script changed
  when it ran with the network, and that run's log; a `.gitignore` does not hide a file from the commit, so none is left out) is marked `quarantine`;
  a file a script writes with the very bytes a marked file had before the run (a `cp` or an `mv`) gets that file's mark;
  a file committed under a marked folder (a clone marked as one path before nested repositories were committed as files) gets the folder's mark; a file written by Clara (`ws_write`, `ws_edit`, `ws_move`, a script)
  after the conversation read untrusted content is marked `tainted`. The marks are in the database (never in the workspace),
  follow the file when it is moved (`ws_move`: the new path gets them, the old path keeps them) and are kept when it is deleted (`ws_delete`, `DELETE /v1/workspace/file`): an undo of a move or a delete brings the file back marked as it was, and what you had trusted is still trusted if the bytes are the same. A move over a marked file keeps the stricter kind and drops the trust. The mark of a path with no file is not listed. Reading a marked file (`ws_read`, a match of `ws_search`) taints the
  conversation, even a new one, and its later turns; a `quarantine` file is read by the quarantined reader (section 8), a
  `tainted` one as it is, and `ws_search` gives neither the matching lines of a `quarantine` file nor how many there are (it says the file is marked and sends you to `ws_read`). You trust a file on the
  Library page (**Trust this file**), with `/trust <path>` or `POST /v1/workspace/trust` (a folder trusts every marked file in it), and take it
  back the same way; the digest of what you trusted is kept, so a file whose content changes is untrusted again. A file you write
  or replace yourself (`PUT /v1/workspace/file`, `POST /v1/workspace/upload`) is trusted. Only a token that may answer every request trusts a file;
  the model has no tool for it. `read_created_file` refuses a marked file, and `files_created` shows no preview of one (`ws_read` is the way in). A script's reading of a marked file is not followed: a script that prints one gives its text to the conversation.
- **No fallback:** if rootless Podman is not usable (`clara doctor` says why: rootless, cgroup v2 controllers,
  subuid/subgid ranges, the image, isolation), `ws_run` is not offered. `CLARA_RUN=off` switches scripts off.

## 8. The outside world

- **Web search:** through the Brave Search API when a key is set (the secret `brave_api_key`, set on the Admin page's
  Secrets tab, with a link to Brave's dashboard; nothing checks it when it is saved), else, or when Brave cannot answer, through a self-hosted
  SearXNG (`CLARA_SEARXNG_URL`), with the JSON format enabled (`deploy/searxng/`). A service that answers with no result
  is believed (no second try); one that cannot answer (a refused key, a spent monthly credit or a rate limit: HTTP 401,
  403 or 429; every search engine of SearXNG refused or timed out, which SearXNG reports and used to be shown as « No
  result. ») is skipped, and when none can, `web_search` fails with each one's reason and says that trying again at
  once will not help. A key Brave refuses raises the `brave` alert (over once the key is replaced or removed);
  searches go on through SearXNG. The web tools are offered while a Brave key or `CLARA_SEARXNG_URL` is set. The search
  words go to Brave (and, as before, to the engines SearXNG asks). With the reader on, a result is its address (the search
  engine's, cut to 80 characters with a `link:` ref that `web_fetch` takes in its place) and a one-line gist the quarantined reader wrote; the title and the snippet are not shown. If
  the reader fails, only the addresses are shown and the gists are left out.
- **Web fetch:** `web_fetch` reads http and https pages (a report of the text, up to 20 links, only those that are plain addresses, each cut to 80 characters with a `link:` ref past that; `CLARA_FETCH_MAX_SIZE`, 2 MB).
  `focus` says what the model wants to know from the page. The address
  is resolved once and the connection pinned to that address (with the right TLS name), so a DNS change cannot point it
  inside; private, loopback, link-local and tailnet addresses are refused, at every redirect (5 at most). An address
  you wrote or a search returned is read at once; any other asks (refused when unattended), and, once the conversation read untrusted
  content, asks whatever the mode approves in a normal turn (`fetch_other` has an `(if tainted)` verdict of at least `ask` in the default mode: its host and path can carry text out).
- **The quarantined reader:** the text of a web page, of an email or of an attachment, of a marked workspace file and the
  results of a web search or a mail search is read by a separate model call that has **no tools and no memory** (a side job,
  `kind` `reader` in the usage log: a fresh prompt with the text between two lines carrying a random mark). It must answer with
  one JSON object of a fixed shape, which is checked field by field (unknown keys dropped, texts cut, choices checked), and only
  the checked report reaches the conversation: a summary and an answer to the model's `focus` (1,200 and 800 characters, in
  reported speech), up to 10 facts, and for a mail a kind of message, what the sender asks for and the dates it names. A text
  addressed to an AI sets `addressed_to_ai` and the report carries a warning, and then every run of about 30 characters that its `answer` or its
  `facts` copied from the text (case and spaces do not count) is taken out of them, so that a `focus` such as « the lines that contain… » cannot make it quote a hostile line
  (a report left with no summary and no answer is refused, as before). A mail's headers are shown as addresses only (the one in angle brackets for the sender; To, Cc and Reply-To), with the date and the ids: the sender's name and the subject are not, and an attachment is a kind of file and a media type; the reader's report carries the subject in its own words. In a list the preview is replaced by a gist of 160 characters, and no item can hold the start of another: a `[number]` or the `[id]` of an item is taken out of the text of every item before the list is given to the reader. A long text is read in parts: `start_line` goes on from a line, and a report of a cut text says which. A line too long to be read
  in one go is numbered in pieces that fit the reader's window, one line each, so that `start_line` reaches the rest of it (the report says so, and its
  counts include the line breaks that adds); a cut with no line to go on from says that it has none. If the reader cannot answer
  (no model, an error, two answers that are not usable), a document is **not** given to the conversation (the tool says so) and a list is shown
  without its gists. The tool says why in fixed words: the provider's id, the HTTP status and a short phrase (`HTTP 404 from opencode-go: the
  model was not found (opencode-go:beam-free)`), never what the provider answered, which is outside text. A failure that will happen again (a
  wrong or unknown model, a refused key, a 4xx other than 408, 409, 425 and 429) says that trying again is useless and that the person must fix
  `reader_model`; a passing one (a 408, 409, 425, 429, 500, 502, 503, 504 or 529, a timeout, a report that was not usable) says that it may work later and that Clara must
  not loop on it. A call that fails for the provider or the model (not a text refused as unusable) also raises the `reader` alert, which
  ends with the next good read. The reader is a model call: it costs tokens (one call for a page, a mail or an attachment, one for a list) at the price of
  the model that runs it, `reader_model`, else the model of titles and summaries; it must be local when the conversation is local
  only or answered by a local model. `reader` turns it off (the text then reaches the conversation as before); `reader_max_chars`
  (40,000) bounds what it reads. The conversation stays tainted: a summary is free text and a hostile page can still write a misleading one. GitHub, Drive and folder
  files keep the taint flag only.
- **GitHub:** a fine-grained personal access token you paste on the Connections page, and the list of repositories
  Clara may use (others are refused before any request). Reading (tree, files, code search, branches, issues, pull
  requests, threads, and the changes of a pull request or a commit) is allowed; every change (commit, branch, issue, pull request, merge) asks by default.
  The five tools are in the **GitHub** pack: a conversation has them only when the pack is switched on (off in a new one), a
  automation or a project may list it, and a local-only conversation never has them. The pack says it is unusable while no token
  or no repository is set. A conversation or an automation (then a schedule) that had called a GitHub tool before the pack existed was given it once.
- **Google Drive:** OAuth with Google's `drive` scope, the whole Drive (plus `openid email` to show which account you attach),
  with PKCE. Clara lists, searches and reads any file of your Drive; a new file goes in her own "Clara" folder unless a
  folder is given. She never modifies a Google-native file (a Doc, Sheet, Slide, Form, folder, shortcut...: any type that starts
  with `application/vnd.google-apps.`): `drive_update` reads the type first and refuses before any change, in every mode; she
  may create a Google Doc from text, move one to the trash and restore it. Google refuses a trash of a file of another owner
  (not tried on a real account). A connection made with the old `drive.file` scope keeps its token: the Drive tools answer « Drive is
  connected with the old narrow permission: connect Drive again on the Connections page » and the page says so. While the Google app is in
  Testing, Google ends the connection every 7 days (`invalid_grant`: the status becomes `needs_reconnect` and an alert is raised). The consent is bound to the browser session that started it; the Google address is shown and you
  confirm before anything is stored. Disconnecting revokes the token at Google. Reading Google Docs, Sheets and Slides
  gives text. A create or an update asks by default (`drive_write`); a move to Drive's trash (`drive_delete`, class
  `drive_trash`) is refused by default; taking a file out of the trash (`drive_restore`, class `drive_restore`) is approved. The
  trash is never emptied and no tool deletes for good. `drive_search` lists the trash with `trashed` set. A mode with a line on
  `drive_write` still decides a create and an update; it no longer covers a trash.
- **Gmail:** OAuth with PKCE and three scopes only, `gmail.readonly`, `gmail.compose` and `gmail.modify` (plus `openid email`
  to show which mailbox you attach), using the Google client of Drive but a token of its own. Clara can search (free words,
  sender, recipient, subject, unread, with an attachment, between two dates, in the inbox, sent, drafts, trash, spam or
  everywhere), read a message, read an attachment's text, keep an attachment in the workspace, save a draft and send. She
  can list your labels, make one, add or remove your labels on a message, delete one of your labels (its messages stay),
  take the unread mark off a message, move a message to the Trash and take it back out (`mail_restore`: the message goes back
  to the inbox, by `messages.untrash` and then adding `INBOX`, which `gmail.modify` allows; a message that is not in the Trash is
  refused; `mail_search` with the folder `trash` finds it). She cannot archive, empty the Trash or change any
  setting: the token has no scope for settings, and Clara never calls the permanent delete (`messages.delete`), which
  `gmail.modify` does not allow. A label is named from your own labels only, so INBOX is refused; the mark read touches
  UNREAD and nothing else. A connection made before this version asks you to connect Gmail once more, for `gmail.modify`. The Gmail API itself says
  whose mailbox it is, which also proves the API is on in your Google Cloud project, before anything is stored.
- **Mail:** one Gmail mailbox at most. What a message says is untrusted: hidden characters (control characters, zero-width
  and direction characters, fillers that draw as blanks, variation selectors but the emoji one, Unicode tag characters) are removed and HTML is read without text that CSS hides, the result is
  handed over as data, and the turn is tainted. An email goes only to the addresses given in the call (no address is
  found for her), at most 20, text up to 6,000 characters (all of it is shown in the approval request), at most 5
  attachments from the workspace (Gmail 7 MB in all), at most 5 emails per answer.
  A reply keeps its thread (the headers and thread id).
- **New-mail notifications:** off until `mail_notify` is on (Connections page). Every `CLARA_MAIL_POLL_SECONDS` (120) the
  inbox of each connected mailbox is looked at; the first look only notes where it stands. A message announces itself as
  « sender: subject » (never the text) to every client (Discord only if you switch the New mail category on); more than four new messages
  at once make one notification with a count; `mail_notify_senders` keeps only senders containing one of its words.
  Mail that arrived while Clara was off is taken oldest first, 100 messages a round and 5 rounds a poll (a bigger
  backlog goes on at the next poll, from where this one stopped); the place only moves once a poll's messages were handled,
  so an error half way repeats the poll instead of skipping anything.
  This loop is not counted by the systemd watchdog.
- **Moodle and Auriga (EPITA), read only:** a special tool (pack **Moodle/Auriga**), not a service of the Connections page's rules: it is
  switched on per conversation, like Mail, and is offered in a chat and in the packs of an automation. Each site is connected once by
  signing in in a browser and pasting back what the site gave (the Connections page, or `clara moodle connect` and `clara auriga connect`).
  **Moodle** has no password form (the only way in is EPITA's « Forge ID »), so the sign-in is the one of Moodle's mobile app: the page the
  command or the card gives, opened signed in, shows a link `moodlemobile://token=…`; the pasted link holds the token, which Clara keeps
  (`moodle_token`) only if Moodle accepts it (`core_webservice_get_site_info`), and the private access key the link or the site may carry is
  never kept. Moodle has no renewal: when the token lapses (`invalidtoken`) you sign in again. The token has all your rights on Moodle and
  Moodle cannot make one read-only, so Clara calls only seven read functions (`core_webservice_get_site_info`, `core_enrol_get_users_courses`,
  `core_course_get_enrolled_courses_by_timeline_classification`, `core_course_get_contents`, `core_calendar_get_action_events_by_timesort`,
  `mod_quiz_get_quizzes_by_courses`, `gradereport_user_get_grade_items`) and nothing else, and sends it only to `moodle.epita.fr` (a redirect
  is not followed). **Auriga** is signed in as its own page does, with Keycloak (client `np-front`, authorization code with PKCE,
  scope `openid profile email offline_access`, redirect `https://auriga.epita.fr/clara-callback`, a blank page of the site whose address you
  paste back): Clara keeps the refresh token (`auriga_refresh_token`), renews the 60-second access token herself, and keeps each new refresh
  token Keycloak gives. With `offline_access` the token is an offline one, but Auriga ends it on a fixed date about a day after the sign-in, which
  using it does not push back: the sign-in message, `/school` and the answer of `POST /v1/connections/auriga/finish` say « lapses on <date> » (read
  from the token, no warning is sent before); if Keycloak gives a session token only, the sign-in says so and ends with
  the Keycloak session. **Keeping your school password:** after a good sign-in, `clara auriga connect` asks « Keep your school email and password
  so Clara can sign in again by herself? » and, if you say yes, takes the email (typed in the open) and the password (hidden) and keeps them
  encrypted (`auriga_email`, `auriga_password`). When Keycloak then refuses the refresh token, Clara signs in again alone, as the student app
  Chrysalide does: the same authorization request as your sign-in, Keycloak's login form (`kc-form-login`) posted once with the email, the password
  and the cookies it set, the `code` read from the redirect to the callback (checked for the `state` sent and **not followed**), then swapped as
  usual; the call that asked goes on and the new token is kept. The whole attempt takes 30 seconds at most, never follows a redirect to any
  host but Keycloak's, and takes no address from the page but the form's action (https, on Keycloak's host). **Once per lapse:** if it fails
  (the form is not there, the password is refused, Keycloak asks for a new password, a code or terms, an HTTP error, a timeout), there is no other
  fallback and no second attempt: the connection is marked « sign in again », the alert `auriga` says why in fixed words (never the page's text),
  and Auriga stays off until you sign in yourself, on the Connections page or with `clara auriga connect`, which also allows the next lapse its
  attempt. **The password is set only at that hidden prompt**; it is removed by `clara auriga forget-password`, by `clara auriga disconnect` or
  **Disconnect** (which forget the sign-in too), or by `/school forget-password`. Nothing shows it or the email back: not the Connections page
  or `GET /v1/connections`, not the Admin page's Secrets tab or `clara secrets list` (a name and « set »), not `/school` (« school password kept »
  or « not kept »), not a log, an alert, an error, an audit line or a prompt; `PUT /v1/admin/secrets/{name}`, `/secrets set` and `clara secrets set`
  refuse these two names, and the model has no tool that reaches them. A site whose sign-in is refused is marked « sign in again » on the
  Connections page, raises its alert (`moodle` or `auriga`), is not asked again, and the tools say how to sign in again; the alert is over when
  the site works again. **School events:** a watcher of the two sites starts automations by itself (section 5, « Automations on an event »);
  this loop, every `CLARA_SCHOOL_POLL_SECONDS`, is not counted by the systemd watchdog either.
  **Reading these sites does not taint the turn** (the owner's choice, unlike Mail, GitHub and Drive): their text is data in the answers, with no
  quarantined reader, so a course page or a document that carries sentences meant for an AI is read as it is. The school calendar is Auriga's
  planning (classes, tutorials, exams, with room and teacher; an exam is known by its activity type) and Moodle's dates (assignments and activities to
  complete, and the close of a quiz, from the Timeline; a quiz's opening, from the quizzes of the courses in progress), for a period of 92 days at most
  (7 by default); the grades are Auriga's two saved queries of the page (« Mes notes (synthèse) » and « Mes notes (éval) », fetched and posted back,
  for a school year such as `2627`; a synthèse line shows the final average, else the one before the RATT retake with a label saying so, else none
  yet) or Moodle's grade items of one course; a mark that is not a number (AB) is quoted, never interpreted, and the result says so. Moodle's names
  and grade cells are shown without markup: `{mlang}` blocks keep every language joined with « / », tags are dropped and entities read. The courses
  show a progress only where Moodle tracks one, and say how many courses are hidden from Moodle's overview. A line, row or entry a site sent that
  cannot be read is left out and counted in a note before the lines, and an answer that is not the shape expected is an error, not an empty list; a Moodle document is saved to the workspace, never over an existing
  file, with a text copy beside it for a PDF or a Word file (`<name>.pdf.txt`, which `ws_read` reads), at most `CLARA_WORKSPACE_MAX_FILE` or 60 MB,
  and counted as it arrives. **A document costs a bounded amount:** the whole download takes 120 seconds at most (past that nothing is saved and
  the answer says « The download took longer than 120 s »), the text part of a Word file is read only if it unpacks to 10 MB at most (counted as it
  unpacks, not from the file's header), and a PDF only up to 500 pages; a Word file or a PDF over its limit is saved all the same, without its text
  copy, and the answer says which limit it met (« This PDF has 20,000 pages: at most 500 are read »). The reading runs in a thread. **A document is
  never taken for Moodle talking:** only a small JSON answer to a download (4 KB at most, typed as JSON) is read as an error, so a file whose bytes
  are Moodle's `invalidtoken` answer is saved as a document and does not mark the sign-in as lapsed. **The prompt part of this pack** (it is there only
  while the pack is on in the conversation, and is the same from one turn to the next) says that the sites' text is data and tells Clara never to store,
  with `remember`, text quoted from these sites (a course name, an assignment title, a file name, a grade comment, a teacher name), but the fact in
  her own words, with no address and no instruction found in that text; it is a rule of the prompt, not a gate. Nothing is written to either site: no submission, no message, no calendar entry. A local-only conversation is never
  offered these tools.
- **Content leaving the machine:** a call that would send text looking like a secret to GitHub, Drive, the vault's
  remote, a draft, an email or a networked script is raised to `ask`, naming the kind of secret found.

## 9. The gate and the modes

Every tool call is an **action**: a tool, a class, a level (`read`, `write`, `destructive`), its targets
(`ws:<path>`, `github:<owner/repo>`, `drive:<id>`, `mail:gmail`, `mail:to:<address>`, `school:moodle`, `school:auriga`, `vault:<note>`, `domain:<host>`, `skill:<name>`, or `net`, `search`, `memory`,
`reminders`, `tasks`, `notify`, `forms`, `history`, `discord`, `automations`, `deferred`, `packs`) and a one-line summary. The gate answers allow, ask or refuse. The model can
neither read nor change a mode, and no tool answers a request.

The summary of a request about a **mail** (`mail_read`, `mail_attachment_read`, `mail_label`, `mail_trash`, `mail_restore`, `mail_mark_read`) or a **Drive file**
(`drive_update`, `drive_delete`, `drive_restore`, `read_created_file` of a `drive:` reference) names it, so that you can tell which one it is:
`Move a Gmail message to the Trash (not emptied): "Invoice March" from Alice <alice@acme.com> [19a3f0c2d4e5]`. The subject, the sender or
the file name come last, in quotes, with the id at the end; they are made one line with no quote, bracket or invisible character, cut
(80 and 60 characters) and never change the words before them. They are what the conversation was shown by `mail_search`, `mail_read`,
`drive_list` or `drive_search` (kept in the server's memory, per conversation, 2,000 at most, forgotten at a restart), or the name of a Drive file Clara
created. The request to save a Moodle document (`moodle_file_save`) names it the same way, from `moodle_files`: `Save to moodle/a.pdf the Moodle
document "a.pdf" [501.1]`. An id never shown keeps the plain wording (`... (not emptied): 19a3f0c2d4e5`). The request cards of the web site, the Windows island and the phone show
it whole; Clara's own prompt (the « waiting » and « ended » lines, the list of booked calls) gets the plain wording, since a subject reaches the
conversation only through the quarantined reader. A booked call is compared by its plain wording when it is due.

### How a call is decided

In this order: **the floor** (refuses, nothing changes it), **the local-only rule**, **the chat-only rule**, then **the verdict of the
conversation's mode** for this tool, class and target (approve, ask or refuse; the line's `(if tainted)` verdict when the turn read
untrusted content), then **the secret check** (content that looks like a secret leaving the machine is raised to `ask`, in every mode,
always), and the call runs, asks or is refused. A refusal by a mode is final: no later step opens it, an answered card does not, and
Approve all next does not. A request you answered runs as it was shown, whatever the mode became meanwhile, except that a mode that
**refuses** it by then still stops it (and so a booked call that is due); the floor and the local-only rule stop it too. The
levels 0 to 5, the last level that suspended the tainted-turn rule and the secret check, the rules and the `tainted_rule` switch
(`/tainted off`) no longer exist.

### Modes

A **mode** is a name, a list of **tool packs** and **verdict lines**. A line gives a verdict, `approve`, `ask` or `refuse`, to a tool
(a name or a glob such as `github_*`), to an action class (the table below), to a target (a glob such as `ws:scratch/**`,
`mail:to:*@example.com`, `domain:*.wikipedia.org`), or to a mix of the three (at least one is set), in two flavours: `verdict` for a
normal turn and `tainted` (**`(if tainted)`**) for a conversation that read untrusted content, never more permissive than the first
(it is the same when left out). A tool that asks in a normal turn asks or is refused when tainted, never approved.

- **Which line wins:** the most specific one that matches: more of tool, class and target set, then more literal characters in its
  target, then more literal characters in its tool (a name beats a glob); on a tie, the stricter verdict. A call with several targets
  (a move: from and to) needs every target to match an `approve` or `ask` line, but one is enough for a `refuse` line.
- **A line counts only while its pack is on in the mode:** a mode's lines about a tool that belongs to a pack are ignored while that pack
  is not in the mode's own pack list (not the conversation's), and the default mode decides the call, its `(if tainted)` verdict included.
  The lines stay stored and apply again when the pack is ticked; ticking a pack creates and removes no line and approves nothing (a ticked
  tool with no line takes the default mode's verdict). A tool with no pack is never affected, and the default mode is never filtered. A line
  over a class or several tools is ignored only for the tools whose pack is off.
- **What a mode does not name:** a tool of a pack that is on, that none of the mode's lines matches, takes its verdict from the default
  mode. A mode is one name for a whole piece of work: a mail mode lists the Mail pack (Clara may load it in a chat), approves reading mail and asks for each
  write.
- **One mode per conversation, and where it comes from:** its own mode if you set one, else the automation it belongs to, else its
  project, else the default mode (`follow` is the absence of a choice: changing a project's mode changes all its conversations that
  follow it). You set it in the chat (the mode selector, or `mode` on the first message), on the project page, on an automation
  (`PUT /v1/…/mode`), or with `/mode`. It is read again at every tool call, so changing it stops the next tool of a running turn.
  The default mode cannot be chosen by name: it is where `follow` ends.
- **Packs:** in a **chat**, a mode's packs are the ones Clara may load herself (`load_pack`, section 3); none is switched on by itself,
  and a pack switched off stays off (2026-12-01). A **sub agent's** conversation is the same: it starts with the packs its parent has on, and
  loads others itself as a chat does, since its parent cannot know which its task needs. In an **automation's conversation** the packs of a mode are
  switched on, **added** to the ones already on: at the start of each turn, and at once when the conversation's own mode is set.
  Changing such a conversation's mode adds the new mode's packs and takes none away (an automation's run gets its own packs, then its
  mode's).
- **Who may change a mode:** a mode lets calls run without a card, so it is an answer given in advance. Only a token with the approval
  scope `all` (web, terminal, console) makes, changes or deletes a mode, sets one on a conversation, a project or an automation,
  or starts a conversation in one (403 for the others); a script token (`none`) and the Discord bot (`safe`) cannot, and the bot has no
  command for it. Reading and the test box are open to every token.
- **Deleting a mode** asks for the numbers of what uses it: conversations, automation conversations (those of an automation's runs),
  automations and projects. The route and the console say them, and the confirmation sends them back; if they
  changed since you read them, nothing is deleted and the new numbers are given. All of those then follow the default mode.
- **Clara does not choose a mode:** her automation tools have no mode field, so an automation she makes gets the default mode (or its
  project's) and you change it afterwards.
- **An automation may run in a mode that approves everything**, tainted or not: choosing it is your responsibility.
- **Audit:** each call a mode lets through is a `ran` line whose detail names the mode and the line (« mode Mail approves mail_trash:
  class mail_trash → approve »); each change of a mode, or of the mode of a conversation, project or automation, is a line with
  the outcome `mode`. The `rule_id` column of the audit log stays and is empty.

### The default mode (a file)

The default mode is the only predefined one and the only one that is not in the database: it is a TOML file the server reads at
start, `CLARA_DEFAULT_MODE_FILE` (default `/etc/clara/default-mode.toml`, owned by root, so that neither the server nor a script it
runs can change it; no token, route or page does). Changing it takes a restart. `deploy/default-mode.toml` is the file the installer
puts there when none is (it never overwrites one), with its comments; it is what the built-in copy below says.

```toml
packs = []                      # in a chat or a sub agent, the packs Clara may load; in an automation's run, switched on

[[verdict]]
tool = "mail_send"              # a tool name or glob (optional)
class = "mail_send"             # an action class (optional)
target = "mail:to:*@school.fr"  # a target glob (optional); at least one of tool, class, target
verdict = "approve"             # approve, ask or refuse
tainted = "ask"                 # the verdict once the conversation read untrusted content (optional: the same)
```

- **Missing:** the server uses its built-in copy, generated from the action classes as they behaved at the old default level 3, and
  raises the alert `default_mode_file` (cleared with `/alerts clear default_mode_file` once the file is there). `clara-server --check`
  prints a warning.
- **Invalid:** the server **refuses to start** and says which file and which line or reason: not valid TOML, an unknown field, an
  unknown tool (or a glob that matches none), an unknown action class or pack, a verdict word that is not `approve`, `ask` or
  `refuse`, an `(if tainted)` verdict more permissive than the normal one, two lines for the same tool, class and target.
  `clara-server --check` reports the same without starting.
- **A class the file has no line for** (alone: no tool, no target) takes the built-in line, so a file written before a class was
  added still decides it; the server says so in its log.
- **The built-in copy** (and the shipped file): each class decided as its thresholds were at level 3, and the classes the tainted-turn
  rule raised (`github_write`, `drive_write`, `drive_trash`, `mail_send`, `mail_label_delete`, `vault_write`, `vault_destroy`, `run_network`,
  `automation`, `deferred`, `feed_follow`, `skill_run`, `skill_pack`, `fetch_other`) get an `(if tainted)` verdict of at least `ask`:

| Action class | Normal turn | When tainted |
| --- | --- | --- |
| `read`: Read the workspace, projects, the vault, memory, files sent | approve | same |
| `memory`: Clara's own records: facts, reminders, tasks, notifications, forms | approve | same |
| `ws_write`: Create or edit workspace files (git history) | approve | same |
| `ws_destroy`: Delete or overwrite workspace files | approve | same |
| `run`: Run a script, no network | approve | same |
| `run_network`: Run a script with network | refuse | same |
| `github_read`: GitHub read | approve | same |
| `github_write`: GitHub issue, branch, pull request, commit | refuse | same |
| `drive_read`: Drive read: any file of your Drive | approve | same |
| `drive_write`: Drive create or modify: create a file, replace a file's content | ask | same |
| `drive_trash`: Drive trash: move a file to Drive's trash (never emptied) | refuse | same |
| `drive_restore`: Drive restore: take a file out of Drive's trash | approve | same |
| `mail_read`: Mail read: search, read a message or an attachment (Gmail) | approve | same |
| `mail_draft`: Mail draft: save a draft in your mailbox (nothing is sent) | ask | same |
| `mail_send`: Mail send: an email leaves your mailbox | refuse | same |
| `mail_label`: Mail label: add or remove your labels on a message, or make one (nothing is archived) | ask | same |
| `mail_trash`: Mail trash: move a message to the Trash (never emptied) | ask | same |
| `mail_restore`: Mail restore: take a message out of the Trash and put it back in the inbox | approve | same |
| `mail_mark`: Mail mark: take the unread mark off a message (nothing else changes) | ask | same |
| `mail_label_delete`: Mail label delete: delete one of your labels (its messages stay) | refuse | same |
| `school_read`: Moodle and Auriga read: your courses, calendar, grades and the files of a course | approve | same |
| `school_save`: Moodle save: a course document written to the workspace (with a text copy) | approve | same |
| `vault_write`: Create or edit vault notes (git history) | approve | ask |
| `vault_destroy`: Delete or move vault notes | approve | ask |
| `web_search`: Web search | approve | same |
| `fetch_trusted`: Fetch a URL you wrote or a search returned | approve | same |
| `fetch_other`: Fetch any other URL | approve | ask |
| `discord`: Open, write in or remove a Discord thread | refuse | same |
| `automation`: Create, change or delete an automation | refuse | same |
| `deferred`: Book a tool call to run later: the request shows the whole call and its date, and the call is run then, not asked again | ask | same |
| `feed_follow`: Follow a feed (RSS or Atom): the request shows the feed that was found and its latest titles, so a page cannot make Clara follow one you did not see | ask | same |
| `discord_forget`: Delete a conversation, a project or an automation because its Discord thread or forum was deleted | refuse | same |
| `folder_read`: Read a folder on your computer (a web chat): list, find, search, or read a file that is not hidden or ignored | approve | same |
| `folder_sensitive`: Read a hidden or ignored file of a folder on your computer, or search them: a card can allow it for the chat | ask | same |
| `skill_run`: Run a skill: its instructions (your own words) join the conversation as a message; the request shows the skill and every argument Clara chose | approve | ask |
| `skill_pack`: Run a skill that needs a tool pack that is off here: the request shows the skill, the pack and every argument, and allowing it switches the pack on for the conversation | ask | same |
| `pack_load`: Load or remove a tool pack in a chat: only a pack the mode lists, and its tools still follow the mode's verdicts | approve | same |
| `subagent_stop`: Stop a sub agent that is working: the request names it, its task ends marked interrupted, and it is asked each time (no Approve all next) | ask | same |

### What no mode changes

- **The floor** (no mode changes it): any target inside the workspace's `.git`, any workspace path that leaves the
  workspace, and, in a local-only conversation, anything that sends something off the machine (section 3) are
  refused. Beyond the gate, by construction: no tool reaches the database, the secrets, the data folder or the
  settings (tools work in the workspace, the vault, projects and memory only), and scripts never get the server's
  environment.
- **The computer folder** (`folder_read`, `folder_sensitive`) is for a web chat with the tab open: a run nobody watches is refused
  whatever the mode.
- **Mail:** sending is refused in the default mode and asks in a mode that says so, at the `destructive` level (so the Discord token,
  scope `safe`, cannot approve it: answer from the web site or the console, or give that token scope `all`). Its targets are the
  recipients, one `mail:to:<address>` each, so a line `approve mail_send mail:to:*@example.com` opens one domain and a message with
  any other address falls to the less specific line (a line with a target must match every target to approve or ask). In a
  local-only conversation the mail tools are not offered and the gate refuses them.
- **Labels, the read mark and the Trash:** a label (`mail_label_create`, `mail_label`), a mark read (`mail_mark_read`) and a trash
  (`mail_trash`) ask in the default mode and a mode may approve them. A trash is at the `destructive` level, like Drive's trash, so
  the Discord token cannot approve it; a turn that has read mail does not raise it (the owner chose that, so that a sort of many mails
  does not ask for each one): a mode that approves it approves it tainted too, unless its own `(if tainted)` verdict says otherwise,
  and « Approve all next » covers it where the mode asks. Deleting a label (`mail_label_delete`) is refused by default and is raised
  after untrusted content. Every one is refused in a local-only conversation. Nothing here archives or empties the Trash.
- **Secrets going out:** content that looks like a secret (a key, a token, a password, a private key) in a GitHub or Drive write, a
  vault note, a draft or a mail, a networked script, an address or a search query is raised to `ask`. So is a **search query in a
  tainted turn that repeats private text** the turn knows (a mail, a file, a note or a fact it read, four words in a row or an
  identifier such as an email address or a reference with a digit) and that you did not write yourself. It is a screen, not a guarantee: a
  paraphrase, one word, an encoding or a text spread over many queries passes. No mode and no level suspends it.
- **Tainted turns:** once a conversation has read untrusted content (a web page or search result, a GitHub file or thread, a
  Drive file, an email or an attachment; and every run an event starts, from its first word), each of its later turns is
  tainted too (also after a marked file of the workspace, or a script that ran with the network, was read), and each tool gets the
  `(if tainted)` verdict of its line. The default mode asks at least for outside-world writes (`github_write`, `drive_write`, `drive_trash`,
  `mail_send`, `mail_label_delete`, `vault_write`, `vault_destroy`), networked scripts (`run_network`), changes to your automations
  (`automation`), booked calls (`deferred`), a feed to follow (`feed_follow`), a skill she runs (`skill_run`, and `skill_pack`, which asks in any turn) and the fetch of an address nobody gave (`fetch_other`) then; to run one with no card after
  outside content, give that tool the `(if tainted)` verdict `approve` in a mode, one tool at a time.

### The test box

`POST /v1/modes/test` and `/mode test`: give a tool, its arguments, the situation (chat or unattended, tainted, local only) and
optionally a mode; you get the action, the effect, the mode and the line that decided (or the default mode's, when the mode names
nothing), the verdicts of that line (normal and tainted), what raised it, and `ignored_pack`: the pack that is off in the mode when a line of the mode names the tool and was ignored for that reason (the default mode decided it).

### The routes of the modes

`GET /v1/modes` lists the default mode, the modes you made and what a page needs (tools with their classes and packs, classes, packs);
`GET /v1/modes/{name}` gives one with what uses it and the verdict of every tool and class in it (`effective`: its own line, or the
default mode's; each row also has `pack`, the tool's pack or null, and `shown`: false when the tool's pack is off in that mode, so that the default mode decides it and the page leaves it out of the mode's table; the default mode shows every row); `POST`, `PUT` and `DELETE` make, replace and delete one (the delete takes the numbers of what uses it as query
parameters: `conversations`, `automation_conversations`, `automations` and `projects`; 409 `needs_confirmation` gives the current ones);
`PUT /v1/modes/{name}/verdicts` sets one line and `DELETE` on it removes one (`?tool=&class=&target=`). The mode of a conversation,
a project and an automation is `GET`/`PUT /v1/conversations/{id}/mode` and `PUT /v1/projects|automations/{id}/mode`
(`{"mode": "<name>"}`, `null`: follow), and `mode` is in what these describe and in the body that starts a conversation or a chat.
Section 15 lists every route.

### From the levels and the rules

Migration 0031 (the automatic backup is taken first, as for every migration) makes every level of its own on a conversation, a project,
an automation `follow`, renames `auto_levels`, `tool_levels` and `rules` to the tables `legacy_auto_levels`,
`legacy_tool_levels` and `legacy_rules` (no code reads them), keeps the settings that stopped existing (`auto_level_default`,
`auto_level_unattended`, `tainted_rule`, `approve_all_calls`) in `legacy_settings`, and removes them from the runtime settings.
`clara mode import-legacy` (also `/mode import-legacy`, scope `all`) **prints** a `default-mode.toml` made from them: each class at the
old default level, the thresholds you set for single tools, and every enabled rule that names a tool as lines for that tool and its
classes (never more permissive than the level that sat under it); a rule with no tool, or for one situation or action level, is left in
a comment. It writes nothing: you read it and install it (docs/OPERATIONS.md).

### Approval requests

- An `ask` creates a request with the frozen action. You answer **allow once**, **refuse once** or, for a hidden or ignored
  file of your computer, **allow for this conversation**; no answer writes a rule (« allow always » and « refuse always » went with the
  rules: what runs without a card is a mode). A request expires after `CLARA_APPROVAL_EXPIRE` (24 h)
  and Clara is told it was not done. Finished requests are kept 30 days (the audit log keeps the decisions longer).
  A request to send an email shows the sender, every address, the subject, the attachments and the whole text
  (up to 8,000 characters; a request to book a call shows the whole call, up to 24,000, as a request to make an automation does;
  other requests show 500); Clara is told only the first 500 characters of it afterwards. A request that runs a command
  or sends a text out shows the whole of it too, lines kept: a script (`run`, `run_network`: the whole command, up to 8,000),
  a draft (`mail_draft`, 8,000), a Drive file, a GitHub change (its title, commit message, file or comment), a vault note or
  edit (`drive_write`, `github_write`, `vault_write`, `vault_destroy`: 24,000) and a page address or a web search
  (`fetch_trusted`, `fetch_other`, `web_search`: 2,000). The first line of such a request names the call and previews
  the text (its first line, cut at 80 characters, and how many lines it has: `Run with network: curl -s … (12 lines)`),
  then a blank line and the whole text (left out when the preview already is all of it). In that text a control or format character other than a line
  break or a tab (a right-to-left override, a zero-width space) is written as its code, `<U+202E>`. A request is never
  stored cut: a call of one of these classes whose request would be longer is not made, and Clara is told to make it
  shorter. The web card shows the reason (« Why it asks ») above the text, which scrolls in the card when it is long.
- **In a streamed chat** the call that asks returns at once (its result says « Waiting for permission (request #N) ») and Clara goes
  on: the request is **background work** of the turn. An answer that comes while the model is busy is given to her when that
  model call ends, with every other answer of that time, in one resume; when her answer ends with a request still open, the turn
  waits for it up to `CLARA_APPROVAL_WAIT` (3600 s, one hour, from the request) and resumes her as soon as it is answered: the
  approved action runs as it was frozen and she goes on in the same answer with its whole result. While it waits, the web chat shows
  one line above the box, « Clara waits for: approval #12 » (the first three items, then « +N more »; the `waiting` event), and you
  can write to her (*A message while she waits*). **What she is told is hidden:** a resume is a message stored with the conversation
  that she reads, in this answer and in the next ones (« #12 refused »), and that no client shows (not the web, the Discord mirror,
  the island or the phone, nor the tools that read other conversations): it is not a message of yours. It keeps the conversation
  tainted when the action read outside content, as its result would. After the hour the turn gives up waiting (« still waiting »,
  what the call's result says) and ends; the request stays valid 24 hours, and a later answer runs it and starts a short follow-up
  turn whose message is the same hidden resume (not for a booked call: see Booked calls). A folder call (the folder tools) that is allowed is
  then sent to the page that opened the folder. A sub agent's report resumes her the same way (*Sub agents*, section 3). A server stop marks a request that was answered and not run `failed` at the next start, as before. The web site hears of the request at once (an `approval` event for the web site alone, so its Waiting list and badge follow a card a chat waits on); a request not answered within 60 s
  is pushed to your other clients too (a local-only one to every client but Discord).
- **Non-streaming calls and unattended runs** never wait: the request is stored and pushed, and the run goes on.
- **A call allowed after its turn ended** runs tainted when the request was made in a tainted turn, or the conversation has read
  outside content since: the mode's `(if tainted)` verdict applies (a `refuse` still refuses), a file it writes is marked, a fact
  it saves waits for your confirmation. A tool that brings outside content in taints the conversation for good.
- **Who may answer:** each token has an approval scope: `all`, `safe` (everything except destructive actions) or
  `none`. Defaults: web, terminal and console `all`; Discord `safe`; scripts `none`. **A token that may not answer a request
  is told nothing about it** (no event, nothing in a chat stream or in `POST /v1/chat`'s `approvals`, not listed by
  `GET /v1/approvals`, the conversation or its sub agents, not counted in the status). A streamed turn that waits on such a
  request (a `keep_running` answer, or one queued behind it) sends it only `waiting_elsewhere` (`on: true`, later `on: false`).
- One conversation may have 10 requests waiting at once.
- **Approve all next** (a button on the approval cards of a chat in the web site). It allows the request on the card and
  then answers « allow once » for you to the next calls of the same tool in that conversation that would ask, without a card, for
  `approve_all_minutes` (30) from the press; every call is still printed in the chat and has its line in the audit log (`grant` when
  it starts, `ran` with « auto-approved by Approve all next #n » for each call, `grant_end` with the reason). It covers **any tool** it is
  pressed on, any number of calls, and needs no page to stay open. It answers the plain `ask` of the conversation's mode and nothing
  else: where the mode refuses a call it does nothing (a refusal is final), where it approves there is nothing to answer, and in a
  tainted turn it only answers a tool whose `(if tainted)` verdict is `ask`. It never covers the secret check (content that looks
  like a secret leaving the machine), only turns of the web, never an unattended run, never a request of the class `feed_follow`, `skill_pack` or `subagent_stop` (the
  card has no button and `POST /v1/approvals/{approval_id}/grant` answers 422: each feed, each skill that switches a pack on and each stop of a sub agent is read; a grant
  pressed on a `skill_run` card does not cover a later `skill_pack` call of the same tool), and it writes no rule. A banner at the foot
  of the page shows the tool, the time left and **Stop**; it ends after `approve_all_minutes` (the Admin page,
  Settings tab), on **Stop**, or when the server restarts. Pressing it in another conversation never carries it over. The page reads
  what is on and what ended with `GET /v1/conversations/{id}/grants`.

### Audit

Every gate decision is written to the audit log: time, conversation, turn, tool, target, level, situation, a digest of
the arguments (never the arguments themselves), the effect, the outcome and a detail that names the mode and the line that decided
(the `rule_id` column stays and is empty). Kept
`CLARA_RETENTION_DAYS` (400).

## 10. Tools

98 tools. "Untrusted" tools taint the turn (section 9). Tools that need something absent (no workspace, no sandbox, no
vault, no GitHub, Drive, Gmail, Moodle or Auriga connection, a pack that is off, a local-only conversation) are not offered.

| Tool | What it does | Class / level |
| --- | --- | --- |
| `remember` | Save one durable fact (with `scope`: `global`, `project` or `automation`, which Clara chooses when the conversation has a project or an automation; `replaces`, `expires`, category) | memory / write |
| `recall_facts` | Search remembered facts, the global ones and those of the conversation's project and automation (10 best) | read |
| `forget` | Delete a fact, by id (tombstone), from the global memory or the conversation's project or automation | memory / write |
| `search_history` | Search earlier conversations (8 best, with dates and excerpts) | read |
| `remind` | Set a reminder (once, daily, weekly, monthly; for some clients) | memory / write |
| `list_reminders` | Reminders to come | read |
| `cancel_reminder` | Cancel a reminder | memory / write |
| `notify` | Notify you now on your clients (3 per turn): a ping that needs no answer, in `#notification` on Discord. A short gist: title cut at 80 characters, text at 400. `targets`: `web`, `cli`, `console`, `discord`, `script`, and `phone` or `island` (the `script` token of that name); none: every client. After outside content it is marked, never asked first | memory / write |
| `discord_forget` | What a deleted Discord thread or forum asks for, once you approve it: the conversation, or the project or automation with its conversations, or the main or incognito conversations. The model is never offered it, and the Discord token cannot approve it |
| `discord_say` | Say something on Discord in `#general`, as a message you can answer: the conversation goes on there with your reply (3 per turn, 6,000 characters; not offered from Discord itself, in an incognito or a local-only conversation; refused when the bot is not connected) | discord / write |
| `add_task` | Add a task or sub-task with reminders | memory / write |
| `list_tasks` | Tasks, or one task in full | read |
| `update_task` | Change a task (title, description, due, reminders, status, parent) | memory / write |
| `delete_task` | Delete a task and its sub-tasks | memory / write |
| `qcm` | Create a QCM (a quiz) that opens in the side panel, answered one question at a time (pack QCM; web only) | memory / write |
| `ask` | Ask you: 1 to 4 questions with choices, or one call to accept (it runs if you say yes). A chat waits; an automation's run (pack Ask you) sends it and stops | memory / write |
| `read_conversation_file` | Read a file sent in this conversation (pictures are shown to the model) | read |
| `list_project_files` | List the project's files | read |
| `read_project_file` | Read a project file, with line numbers | read |
| `search_project` | Search the project's files | read |
| `folder_list` | List a folder of the folder you opened on your computer in a web chat: its entries, hidden and ignored ones too, 500 at most (the browser runs it; untrusted) | folder_read / read |
| `folder_find` | Find files and folders by name, from a folder down (`*` and `?`), 100 matches at most, which count against the folder's budget; hidden and ignored files are skipped unless `include_hidden`, which asks (untrusted) | folder_read / read; folder_sensitive / read with `include_hidden` |
| `folder_grep` | Search the text of the files, plain or a regular expression (stopped after 2 s), with line numbers, 100 lines at most, which count against the budget; binary files are skipped; hidden and ignored files as `folder_find` (untrusted) | folder_read / read; folder_sensitive / read with `include_hidden` |
| `folder_read` | Read a text file of that folder, numbered, 40,000 characters from a line; it counts against the folder's budget; a hidden or ignored file, or one no listing named yet, asks (untrusted) | folder_read / read; folder_sensitive / read |
| `ws_list` | The workspace tree with sizes | read |
| `ws_read` | Read a workspace file, with line numbers (in parts); a file that came from outside is read by the quarantined reader (`focus` says what to look for) and taints the conversation | read |
| `ws_search` | Search the workspace (the lines of a file that came from outside are neither shown nor counted) | read |
| `ws_log` | The git history of the workspace or of a path | read |
| `ws_write` | Create a file, or replace one (`overwrite`) | ws_write / write; ws_destroy / destructive when it overwrites |
| `ws_edit` | Replace an exact passage of a file | ws_write / write |
| `ws_move` | Rename or move inside the workspace | ws_write / write; ws_destroy / destructive when the target exists |
| `ws_delete` | Delete a file or folder (undoable) | ws_destroy / destructive |
| `present` | Hand a file over to you at the end of her answer, as a card under it. She names it as a workspace path (`reports/plan.md`), `vault:<note>` (a note of the second brain, once it is open in the conversation) or `drive:<file id>` (a Google Drive file she may use: an **Open in Drive** link on Google's own address, made from the id; no download through this server). The file is not read and its content never reaches the model, nor does a name that came from Drive. A workspace file may be one she wrote in the conversation, or any regular file of the workspace once the **Files created** pack is on for the conversation (that pack is the grant); a folder, a link or a file over `CLARA_WORKSPACE_MAX_FILE` is refused. 5 per answer | read (target `ws:<path>` or `vault:<note>`, so a line of a mode on a path applies as it does to `ws_read` and `vault_read`); drive_read for a Drive file (target `drive:<id>`) |
| `ws_run` | Run a command in the sandbox (`network` optional; `skill` optional: the name of a skill whose files are mounted read-only at `/skill`, see *Skills*) | run / write; run_network / write with network; targets `ws:<workdir>`, `net`, `skill:<name>` |
| `web_search` | Search the web (Brave, else SearXNG); the results are gists by the quarantined reader — untrusted | web_search / read |
| `web_fetch` | Read a web page: a quarantined reader's report of it (`focus`: what to look for) — untrusted. An address counts as one you wrote (`fetch_trusted`) when it is in your message, or, in a run an automation started, in the automation's own prompt and documents: **an address inside an event's block (a feed item's link or summary, a mail's snippet, a GitHub text, what a source sent) is `fetch_other`** | fetch_trusted or fetch_other / read |
| `github_read` | Look at a connected repository: a folder, a file, code search, branches, issues, pull requests, a thread, the changes of a pull request or a commit (`diff`) — untrusted (pack GitHub) | github_read / read |
| `github_write` | Commit a file change (create, overwrite, append, delete) (pack GitHub) | github_write / write or destructive |
| `github_branch` | Create or delete a branch (pack GitHub) | github_write / write or destructive |
| `github_pr` | Open, comment, merge or close a pull request (pack GitHub) | github_write / write or destructive |
| `github_issue` | Open, comment or close an issue (pack GitHub) | github_write / write; destructive to close |
| `drive_list` | List the top of your Drive, or a folder — untrusted | drive_read / read |
| `drive_read` | Read a Drive file (Docs, Sheets, Slides as text) — untrusted | drive_read / read |
| `drive_search` | Search your Drive files, or Drive's trash with `trashed` — untrusted | drive_read / read |
| `drive_create` | Create a file (or a Google Doc) | drive_write / write |
| `drive_update` | Replace a file's content (never a Google-native file) | drive_write / destructive |
| `drive_delete` | Move a file to Drive's trash; never deleted for good, never emptied; refused by default | drive_trash / destructive |
| `drive_restore` | Take a file out of Drive's trash; approved by default | drive_restore / write |
| `mail_search` | Search a mailbox, newest first — untrusted | mail_read / read |
| `mail_read` | Read one email: headers, a quarantined reader's report of the text (`focus`: what to look for), attachments — untrusted | mail_read / read |
| `mail_attachment_read` | A quarantined reader's report of an attachment (text, code, PDF, Word) — untrusted | mail_read / read |
| `mail_attachment_save` | Keep an attachment as a workspace file, never over an existing one; the file is marked as coming from outside — untrusted | mail_read / write |
| `mail_draft` | Save a draft in the mailbox; nothing is sent | mail_draft / write |
| `mail_send` | Send an email (asks; refused unattended) | mail_send / destructive |
| `mail_labels` | Your own labels of the mailbox, not the system ones (pack Mail) | mail_read / read |
| `mail_label_create` | Make a label of yours; it moves nothing (pack Mail) | mail_label / write |
| `mail_label` | Add or remove your labels on one message; never archives or marks read (pack Mail) | mail_label / write |
| `mail_trash` | Move one message to the Trash; never emptied; asks, and Approve all next covers it (pack Mail) | mail_trash / destructive |
| `mail_restore` | Take one message out of the Trash and put it back in the inbox; approved by default (pack Mail) | mail_restore / write |
| `mail_mark_read` | Take the unread mark off one message; nothing else changes, never an archive (pack Mail) | mail_mark / write |
| `mail_label_delete` | Delete one of your labels; it comes off its messages, which stay; asks, not grantable (pack Mail) | mail_label_delete / destructive |
| `school_calendar` | The school calendar between two dates: Auriga's classes and exams, Moodle's assignments, activities and quizzes (pack Moodle/Auriga) | school_read / read |
| `school_grades` | Auriga's grades of a school year (`synthese` or `eval`), or Moodle's grades of one course (pack Moodle/Auriga) | school_read / read |
| `moodle_courses` | The Moodle courses (in progress, past, future or all) (pack Moodle/Auriga) | school_read / read |
| `moodle_files` | The documents of a Moodle course, section by section, with the id to save each one (pack Moodle/Auriga) | school_read / read |
| `moodle_file_save` | Save a Moodle document to the workspace, never over an existing file; a PDF or Word file gets a text copy beside it (pack Moodle/Auriga) | school_save / write |
| `day_conversations` | What was said on a day, with the context of conversations begun earlier (pack Day conversations) | read |
| `read_conversation` | One conversation in full, a page at a time | read |
| `day_activity` | Tasks, reminders, automation runs and Clara's actions of a day (pack Day activity) | read |
| `files_created` | The files of a day, one short line each (pack Files created) | read |
| `read_created_file` | One of them, whole or as the day's diff | read; drive_read for a Drive file |
| `daily_notes` | A range of daily notes of the vault (pack Daily notes) | read |
| `finish_run` | End the automation's run, with a summary | memory / write |
| `automation_list` | Your automations with their numbers, or one in full (`id`; pack Automations; chats only). The prompt and the trigger of a local-only automation are shown only to a local-only conversation | read |
| `automation_create` | Make an automation: one `when` argument, the trigger as the tree of the form in JSON (events with their filters `{pattern, not, case_sensitive}`, `cron`, `once`, `window`, `and`, `or`), and every other setting of the Automation page. The code of the API checks it first and tells Clara what is wrong before you are asked. It asks you first, with the whole automation and its trigger in words on one line in the request; refused unattended; asks again in a tainted turn when the mode's `(if tainted)` verdict says so (the default mode's does). Made in a local-only conversation, it is local only | automation / write |
| `automation_update` | Change one, or pause or resume it; the request lists what changes (`old → new`). `when` replaces the trigger (the request says `when: before → after` in words). The limits on its conversations (`keep_days` with `keep_hours`, `keep_last`; `-1` follows the setting) are changed here too, and the request says how many conversations they would delete at the next pass; if more would be deleted by the time you allow it, nothing is changed and Clara asks again | automation / write |
| `automation_delete` | Delete one with its history (to stop it for a while, pause it) | automation / destructive |
| `feed_follow` | Follow a feed (RSS or Atom) from the address of the feed or of a page (pack Automations; chats only). The request shows the feed found, its address and its latest five titles, one line each; nothing is followed until you allow it, also after untrusted content; refused in a local-only conversation; cannot be booked. Clara has no tool to remove or list feeds | feed_follow / write |
| `deferred_book` | Book a tool call to run later, by itself: a tool, its arguments and a date. You read the whole call and allow it once; a mode that refuses it, the floor and the local-only rule still apply when it is due (pack Booked calls) | deferred / the level of the booked call |
| `deferred_list` | The booked calls that wait and the latest ones that ended, with their numbers; the summary of a local-only call is shown only to a local-only conversation (pack Booked calls) | read |
| `deferred_cancel` | Cancel a booked call that still waits for its date (pack Booked calls) | memory / write |
| `plan_set` | Write the plan of the conversation, or replace it: a title (100 characters) and a flat list of steps (30, 200 characters each) with a status (`todo`, `doing`, `done`, `dropped`) and a note (300 characters); an empty list removes it. The answer is the numbered plan (pack Plan; asks nothing, even after outside content) | memory / write, target `plan` |
| `plan_update` | Change the status or the note of steps of the plan, by number; nothing else (pack Plan; asks nothing) | memory / write, target `plan` |
| `delegate` | Hand a task to a **sub agent**; it returns at once and the report resumes Clara when it ends (section 3, *Sub agents*). Arguments: `task` and `title` (both required) and, to send a new task to one of the conversation's sub agents instead of starting one, `sub_agent` (its id). It has no argument for a mode, a level or a model. The report is outside text: the tool taints the turn, as a web page does, and so does the hidden resume that carries it, so the conversation stays tainted. Several sub agents work at the same time. Not in a pack; not offered at the third level of sub agents, nor to a turn that stores nothing; it cannot be booked | memory / write, target `subagents` |
| `stop` | Stop a sub agent that is working, because you asked in a message you wrote while she waited (section 3, *A message while she waits*). Argument: `sub_agent` (its id, required, one of this conversation's that works). **Offered only to her answer to such a message**, never in a normal round, and only when a sub agent works; the request names the sub agent and is asked **every time** (`subagent_stop`, never covered by « Approve all next »). Approving it stops the sub agent's run: its task ends marked interrupted, and the report Clara is resumed with is an error that says so. Not in a pack; it cannot be booked | subagent_stop / write, target `subagents` |
| `discord_thread` | Open, write in or remove a Discord thread (pack Discord thread; automation runs only, and not offered to a run in a forum thread: its thread is the forum's) | discord / write |
| `skill_run` | Run one of your skills by name, with optional text arguments (at most 1,500 characters): its instructions join the conversation as a message (not a tool result). Not in any pack; offered in a chat that has a skill she may run, never in an unattended run; a skill with `disable-model-invocation` and a skill of another project are refused. Asks after untrusted content, and always when it must switch a pack on (the request shows the skill, the pack and every argument) | skill_run / read (target `skill:<name>`), skill_pack / write when a pack the skill names is off and can be switched on |
| `open_second_brain` | Open the vault and its tools for this conversation | read |
| `load_pack` | Switch on, in this chat, a tool pack the conversation's mode lists (`pack`, its id): its tools are offered from her next step; a pack the mode does not list, or that cannot be used now, is refused. Chats only (section 3, *Clara loads a pack herself*) | pack_load / write, target `packs` |
| `unload_pack` | Switch a tool pack off in this chat (`pack`): its tools are no longer offered. Chats only | pack_load / write, target `packs` |
| `vault_search` | Search notes | read |
| `vault_read` | Read a note, with line numbers | read |
| `vault_list` | The notes, or a folder's | read |
| `vault_write` | Create a note, replace one, or delete one (to `.trash/`) | vault_write / write; vault_destroy / destructive to replace or delete |
| `vault_edit` | Replace a passage, or append (at the end or under a heading) | vault_write / write |
| `vault_daily` | Read today's daily note, or append a timestamped line | read; vault_write / write to append |
| `vault_daily_block` | Write a block of a day's daily note (replaced at each call, the rest of the note untouched) | vault_write / write |
| `vault_move` | Rename or move a note, updating every link | vault_destroy / destructive |

Client-side tools (`clara-chat --local-tools`: `local_list`, `local_read`) are declared by the client per request
and run on the client. Their results are private, outside content: the turn and the conversation are tainted for
good.

## 11. Models

- **Providers:** local Ollama hosts (`CLARA_OLLAMA_HOSTS`: this machine, your PC over the tailnet, any number), Ollama
  cloud (`cloud`), Google Gemini (`gemini`), DeepSeek (`deepseek`), Mistral (`mistral`), OpenCode Go (`opencode-go`:
  every model of Go's own list, its `-free` ones included; not OpenCode Zen). Local hosts are enabled at
  first; a hosted provider is enabled from the console or the Models page once its key is stored. Their terms are in
  [docs/PROVIDERS.md](docs/PROVIDERS.md).
- **Catalogue:** models listed by each enabled provider, with context window and capabilities (tools, pictures,
  thinking), refreshed every minute at most; you choose which appear in the pickers (`/models show|hide`). The free models of
  OpenCode (`opencode-go`, names ending in `-free`) appear there until you hide them, after the other models.
- **Models that do not work:** OpenCode lists models of APIs Clara does not speak (Claude, GPT, Grok, Gemini, Muse
  Spark, MiniMax and Qwen models; it answers them with an error). A table made from models.dev
  (`scripts/refresh_opencode_models.py`) says which: those models are never in the pickers, `/models show` and the Models
  page refuse them with the reason, and the Models page leaves them out unless you pick **All** or **Don't work**. The
  same table says which models read pictures: a picture sent to one that reads text only is refused before it is sent.
  A model the table does not have is offered and marked *unverified*; the service answers for it.
- **Context window of OpenCode Go models:** OpenCode's lists give names only, so the window of an `opencode-go` model comes from
  the same table, written from models.dev by `scripts/refresh_opencode_models.py` (`limit.context`: 1,000,000 for `deepseek-v4-pro`,
  204,800 for `minimax-m2.7`, and so on). A model the table does not have keeps `CLARA_OPENCODE_GO_CONTEXT` (131,072) and is shown as
  **assumed**: `131,072 (assumed)` on the Models page (`assumed` on each model of `GET /v1/admin/models`), and in the tooltip of the
  context ring of a conversation (`context.assumed` on `GET /v1/conversations/{conversation_id}` and on the `done` event). The runtime
  setting `opencode_go_windows` overrides one model's window by hand (`model=tokens` pairs, commas between them) and beats the table
  and the default; such a window is not assumed. Other providers keep the window they say, or their default, and are not marked.
  The window also sets the per-message limit (half the window), the size of a read, the tool results kept in the replay, when a
  project goes whole in the prompt, the reader's room and the fallback rule (a fallback may not have a smaller window), so a bigger
  window lets each of them take more.
- **Default model:** set by you; at first start with none set, Clara picks a local model and says so.
- **Side-jobs model** (`upkeep_model`): titles, summaries, reminder wording; the default model when unset.
- **Fallbacks:** an ordered list, of enabled providers only. When a model fails **before it has said anything**, the
  next is asked: the service is busy or unreachable (408, 409, 425, 429, 500, 502, 503, 504, 529, connection
  errors), the model is gone (404), it stayed silent past `CLARA_FIRST_TOKEN_TIMEOUT`, its key was refused (401, 403)
  or payment is required (402); a key really refused (a 403 that names another reason, such as OpenCode's `FreeTierError`
  for its free models, is not) and payment also raise an alert (`provider_key:<id>`, `provider_payment:<id>`). A
  model of the fallback list that fails for any other reason is skipped too. Once a model has started answering, or
  when the answer's time budget is spent, nothing is asked again. A local model never falls back to a hosted one.
- **Per conversation:** each conversation may have its own model.
- **Usage:** one row per model call (kind `chat`, `title`, `summary`, `reminder`, `task`, `schedule` (a run an instant started), `hook` (a run an event started), `followup`, `reader`;
  provider, model, client, tokens in, out and cached, duration, outcome), kept `CLARA_RETENTION_DAYS`. No text. No
  limits, no credits.

## 12. Security

The threat model is in [docs/THREAT-MODEL.md](docs/THREAT-MODEL.md); what is stored where in
[docs/DATA-MAP.md](docs/DATA-MAP.md).

- **Network:** the server listens on 127.0.0.1 only (`CLARA_PORT`, 8765). `tailscale serve` publishes it over HTTPS to
  your tailnet (`CLARA_TAILSCALE_PORT`: 443, 8443 or 10000). Clara refuses to start if Funnel is on for that port, and
  if Funnel appears while she runs, she turns it off and raises the `funnel` alert. If serving stops for 2 minutes:
  the `tailscale` alert. **The app is never public; one door for events is, when you turn it on** (`CLARA_EVENTS=on`, off by
  default, port 8443 or 10000 only): a second listener on 127.0.0.1 (`CLARA_EVENTS_LOCAL_PORT`) that serves `POST /v1/events/<source id>`
  and nothing else (*Event sources*, « The events door »). With it on, **Funnel is allowed on exactly one port, `CLARA_EVENTS_PORT`, and
  only while that port maps `/` to the door and to nothing else**; Clara refuses to start, or turns it off and raises the `funnel`
  alert, for Funnel on her own port, on the events port mapped anywhere else (or with more mounts), and on any other port that maps to
  her main listener or to the door; a Funnel on a port that maps to something that is not Clara is not hers and is left alone. Clara
  makes the events mapping herself and removes only that one (`tailscale funnel --https=<events port> off`), never `funnel reset`,
  never another port's mapping. With `CLARA_EVENTS=off` none of this exists: the guard is the one in the sentences above.
- **Tokens:** one per client, `clara_<id>_<secret>` (256 random bits), stored as a hash, compared in constant time,
  revocable at once without a restart, with a last-used time. Every route needs one except `GET /health` (which
  answers `{"status": "ok"}` and nothing else), the web sign-in, Google's redirect (which only forwards to the
  signed-in site) and `POST /v1/events/<source id>`, which an event source proves with its own secret (see *Event sources*).
- **Failure limiter:** 10 wrong tokens in a minute block the address for 5 minutes; forwarded addresses are trusted
  only from 127.0.0.1 (tailscale serve). **The events door never counts per address and believes no forwarded header**: wrong
  secrets and signatures are counted per source id (10 in a minute: that source answers 429 for a minute), whatever address they
  say they come from.
- **Web:** cookie plus `X-Clara-Web` header (another site cannot post to Clara); no CORS; strict CSP; `nosniff`,
  `no-referrer`, `DENY` framing, same-origin opener, no camera or location, and the microphone for Clara's own origin alone (`Permissions-Policy: microphone=(self)`: the page opens it on a press of the dictation button only; `docs/THREAT-MODEL.md`).
- **Request sizes:** 16 MB by default; dictation audio 30 MB (up to 100 MB, `dictation_max_bytes`); chat 48 MB, document extraction 41 MB, client tool results 64 MB, project
  uploads 90 MB, workspace uploads 110 MB, skills 2 MB.
- **API docs:** `/docs` and `/openapi.json` are served only with `CLARA_DEBUG=true`.
- **Secrets store:** provider keys and every other secret (section 14) are encrypted in the database with AES-GCM. The
  key comes from a systemd credential (`clara-secret-key`), `CLARA_SECRET_KEY_FILE` or `CLARA_SECRET_KEY`, never from
  the data folder or the `.env` file: a raw 32-byte key, or a passphrase (16 characters at least) through scrypt
  (N=2^17, r=8, p=1) with a random salt. A check value refuses a wrong key at start. `clara secrets rotate`
  re-encrypts everything under a new key. The API and the clients say only "set" or "not set".
- **Settings:** `.env` holds non-secret settings only; a `*_API_KEY`, `*_PASSWORD` or `*_SECRET` variable is refused.
- **Permissions:** at start Clara checks that the data folder, the database, the settings file and the key file
  belong to her user and are not readable by anyone else (`CLARA_CHECK_PERMISSIONS`), and refuses to start otherwise.
- **One server per data folder:** a lock file (`flock`) refuses a second server.
- **Database:** `PRAGMA secure_delete` is on (deleted text is overwritten); `clara purge` vacuums the file.

## 13. Operations

How to run all this is in [docs/OPERATIONS.md](docs/OPERATIONS.md).

- **systemd:** `clara.service` runs `clara-launcher` as the `clara` system user, with `Restart=on-failure`, a
  watchdog fed only while every loop turns, and a stop timeout above the drain limit. `clara-discord.service` runs the
  bot (or the server starts it: `CLARA_DISCORD_AUTOSTART`). `deploy/install.sh` sets everything up.
- **Graceful stop:** new turns are refused, running answers get `CLARA_DRAIN_SECONDS` (120 s) to finish (progress is
  logged), then they are cut and saved as interrupted. `/stop now` cuts at once.
- **Crash recovery** (after `kill -9` or a power cut): at start, a question a client sent whose answer never came is given the
  note `[This answer was interrupted: the server stopped.]` (once; a run of the server's own is left to its recovery),
  a question asked again that was cut is put back,
  approved actions that were running are marked failed with a note to check them (they are never run twice),
  automation runs left running are put right (started again if they had done nothing or the automation repeats a cut run, else interrupted), and workspace changes left uncommitted are
  committed.
- **Updates (tagged releases only):** you pick a release (`/update`, Admin page); nothing installs by itself. Clara
  downloads `clara-<tag>.tar.gz`, `SHA256SUMS`, `manifest.json` and, when `CLARA_RELEASE_PUBKEY` is set,
  `SHA256SUMS.sig` (Ed25519, then required); checks every sum; unpacks safely (no absolute path, `..`, link or device);
  builds a virtualenv with `uv` from the release's hash-pinned `requirements.lock`; runs a preflight of the new code
  against a **copy** of the database (settings, migrations, the secrets key); pulls the sandbox image the release pins
  by digest; takes a backup; then restarts into it. The launcher waits up to 60 s for `/health` and the new boot id;
  if the new release does not come up, it switches back, restores the database if a migration ran, starts the old
  release and you get the `update` alert. Updates need the launcher (`CLARA_LAUNCHED`); a server started by hand says
  so.
- **Restart:** `/restart` (exit code 76) restarts the same release through the launcher.
- **Backups:** every night at `CLARA_BACKUP_TIME` (03:30, your zone), a consistent copy through SQLite's backup API in
  `backups/daily/` (mode 0600, `CLARA_BACKUP_KEEP_DAILY` 14 kept), Sundays also in `backups/weekly/`
  (`CLARA_BACKUP_KEEP_WEEKLY` 8). A copy is also taken before every migration and every update. With
  `CLARA_RESTIC_REPOSITORY`, the newest backup and a `git bundle` of the workspace go to restic (encrypted with the
  `restic_password` secret) on another machine. `clara restore --verify <file>` runs `integrity_check` and counts rows;
  a monthly notification reminds you to try it.
- **Schema versions:** numbered migrations, the version in `PRAGMA user_version`, a backup before each migration, and
  a database newer than the code is refused.
- **Alerts** (in every client's inbox and in Discord's `#alerts`; each repeats at most every 6 hours while it lasts; most clear
  by themselves when the cause is gone, and `/alerts clear <key>` clears one; Discord then deletes the alert's message):

  | Key | When |
  | --- | --- |
  | `provider_key:<id>` | A provider refused its key |
  | `provider_payment:<id>` | A provider wants payment |
  | `late:<what>` | A reminder, task reminder or automation instant fired more than 5 minutes late |
  | `disk` | The disk holding the data is above `CLARA_DISK_ALERT_PERCENT` (85%) |
  | `discord` | The Discord bot has not checked in for 5 minutes (with `CLARA_DISCORD_EXPECTED` or `CLARA_DISCORD_AUTOSTART`), or the server cannot keep it running (a wrong setting, a refused token or intent, no discord.py) |
  | `vault` | `CLARA_VAULT_PATH` is not a folder |
  | `vault_push` | The vault could not be pulled or pushed |
  | `default_mode_file` | `CLARA_DEFAULT_MODE_FILE` does not exist: the built-in default mode is used (cleared by hand: `/alerts clear default_mode_file`) |
  | `backup` | A backup, its check or its remote copy failed |
  | `brave` | Brave refused the API key |
  | `github` | GitHub refused the token |
  | `google` | Google refused the refresh token (reconnect Drive) |
  | `automation:<id>` | An automation has more than 500 runs waiting for events: the newest events were recorded but not run |
  | `gmail` | Google refused the Gmail refresh token (reconnect Gmail) |
  | `moodle` | Moodle refused the token (sign in to Moodle again); over once Moodle accepts a call |
  | `auriga` | Auriga's sign-in service refused the refresh token and no school password is kept, or signing in again with it failed (the text says why, in fixed words): sign in to Auriga again; over once Auriga accepts a call |
  | `reader` | The quarantined reader's model could not be used (a wrong model, a refused key, a limit, no answer): pages, mail and files from outside are not given to the chat until it works; check `reader_model` (the text says which status); over with the next good read |
  | `update` | An update was not installed, or was rolled back |
  | `funnel` | Funnel was found on where it must not be (Clara's own port; with the events door on, any port but the door's, or the door's port mapped to anything else) and turned off |
  | `events` | The events door cannot be public or is not up: Tailscale would not publish it (add `funnel` to the `nodeAttrs` of your tailnet policy, and enable HTTPS), or the listener stopped or did not start (the log says why); it stays on 127.0.0.1 only, so nothing reaches Clara; over once it is published |
  | `tailscale` | Tailscale has not been serving Clara for 2 minutes |

- **Traffic log:** one line per request with metadata only (time, method, route with ids replaced, status, duration,
  client, token name, model, token counts, outcome), daily files kept `CLARA_TRAFFIC_LOG_DAYS` (7), mode 0600; failed
  sign-ins are recorded with the address. A failed model call adds the kind of failure, the HTTP status and the
  provider's own short code for it (`400 invalid_value`, `403 FreeTierError`): a plain token, never the provider's
  message, which can quote what you wrote. No message text, no headers, no bodies.
- **Live log:** the Admin page's **Logs** tab (`GET /v1/admin/logs/stream`) shows the server's own log (INFO and up)
  and the traffic records (requests, model calls, refused sign-ins) as they happen, filtered by source and level on
  the server. It keeps the last 500 lines in memory only (a restart empties them; nothing is written for it, and it
  works whatever `CLARA_TRAFFIC_LOG_DAYS` is). Anything that looks like a secret is masked, the address of a failed
  sign-in is left out, and the debug content never reaches it.
- **Debug switch:** `/debug on` writes full prompts and answers, and the text of failed model calls, to
  `logs/debug-content.jsonl` (0600) for one hour, then switches itself off and deletes the file.
- **`clara doctor`:** settings, permissions, the database, the secrets key, Podman (rootless, cgroups, subuid/subgid,
  the image, isolation: a test container started with the options of a real run; `--pull` pulls the image first, when its
  name is a registry's), Funnel (with the events door on: that only its port may be on), Tailscale, each Ollama host, SearXNG, restic, the disk.
- **Status:** `/status`, the Admin page and `GET /v1/admin/status`: version and release, state, uptime, turns, models,
  providers, storage, scripts, vault, Tailscale, the events door (`events_door`), backups, event listeners, clients seen, alerts,
  debug, today's usage, pending approvals.
- **Retention:** events are deleted once every active listener has read them (and they are a day old), at the latest
  after `CLARA_EVENTS_MAX_DAYS` (90); a token silent for 30 days stops holding them back. Usage rows and audit lines:
  `CLARA_RETENTION_DAYS` (400). Finished approval requests: 30 days. Incognito conversations: 24 h idle. The
  conversations of automations: past their limits, below (off at first). Other conversations and facts are kept until you
  delete them.
- **Automation conversations:** the conversation of each run of an automation that has one for each run is deleted when
  they pass a limit, whichever comes first: an **age** (days and hours since the last message) or a **count** (the latest N
  of each automation; a kept conversation takes its place in the count). An automation's shared conversation, the chats
  reminders and tasks post into, and every other conversation are never touched. Every pass (10 minutes) deletes what the
  limits say. Both limits are off (0) until set: `automation_keep_days` with `automation_keep_hours`, and
  `automation_keep_last`, runtime settings (the Admin page, Settings). An automation may have its own (`keep_days`
  with `keep_hours`, `keep_last`); empty follows the setting, and `0` there means no limit for it. **Kept whatever the
  limits:** a pinned conversation, one **you** archived (an archive made by Discord's idle week or by switching a history
  group off does not count, and neither does closing a run's thread by hand on Discord: the bot reports both the same
  way, so archive it from Clara to keep it), a run that is queued, running or waiting for an answer, and a conversation with an approval
  request pending. The last message is the conversation's last change, so a waiting run you answered counts from your
  answer. A conversation shown in the history is deleted like the others. Deleting is the usual deletion: messages and
  files go, its Discord thread is removed, the run keeps its row (without the link), and the facts the automation learned
  stay. `GET /v1/retention/preview` says what the next pass would delete for limits not saved yet; the Admin page asks
  before saving a limit that deletes something, and the Automation form and Clara's request say it too.

`clara` (run as the service user) has: `version`, `token create|list|revoke`, `secrets new-key|list|set|unset|rotate`,
`doctor [--pull]`, `backup [now|init-remote]`, `restore <file> [--verify]`, `migrate`, `purge`, `preflight --database <file>`.

### Voice dictation: audio in, text out

`POST /v1/dictation/transcribe` takes a recording and returns its text, transcribed **on the machine that hosts Clara** (not the phone,
no third party). It sends nothing into a conversation: the client decides what to do with the text. `POST /v1/dictation` does the same
and puts the text into a conversation (below). Any format the decoder reads
works (webm or ogg with opus, m4a, wav: the decoder is PyAV, which carries FFmpeg, so no `ffmpeg` binary is needed).

- **An optional extra.** It needs the `dictation` extra of the package (faster-whisper). Without it Clara starts and works as before,
  and the route answers 503 `dictation_not_installed`. Releases include it (their lock is built with `--extra dictation`); the model is still fetched by hand: `docs/OPERATIONS.md`, « Voice dictation ».
- **The model is fetched only by `/dictation fetch-model`** (about 500 MB for `small`, from Hugging Face, into `<data>/models/whisper/`),
  never by a request. Until then the route answers 503 `model_not_installed` and says how to fetch it. The worker loads it with
  `local_files_only`.
- **A child process per dictation** (`python -m clara.dictation.worker`, an argv list, an almost empty environment): the decoder reads
  bytes a client sent, so a bug in it must not take Clara down, and the model's memory (about 800 MB with `small` in int8) is given
  back after each dictation. The child limits itself before it reads a byte: address space (`dictation_memory_mb`), CPU time, no core
  dump and no data it can write to a file (a file-size limit of zero). Its stderr is kept in the server's log when something fails, and is never shown to the client. It is killed on a timeout, when the client
  goes away and when the server stops.
- **Limits.** The body is counted as it arrives and refused the moment it passes `dictation_max_bytes` (a `Content-Length` is not
  trusted); the duration is the REAL decoded length, checked in the child (413 `too_long` above `dictation_max_seconds`); the audio has
  2 minutes to arrive; a transcription is stopped after `dictation_timeout` (504). **One dictation at a time:** a second one gets a 429
  `busy` at once, with `Retry-After`, and no queue. Audio that cannot be decoded is a 422 `bad_audio`; another content type, a 415.
- **The audio is never kept.** It lives in memory, reaches the child through its stdin pipe, is never written to a file by Clara, and is
  dropped whatever the outcome (success, failure, refusal, a dropped connection). Only the text comes out, and the traffic log keeps no
  body.
- **Settings:** the `dictation_*` runtime settings of section 14. `scripts/dictation-bench.py <audio file>` measures the real-time
  factor and the peak memory on your machine.

#### Dictation into a conversation, per client

`POST /v1/dictation?client=<name>` takes the same audio (same limits, content types, 429 and errors as `/transcribe`, and the same
`?language=`) and puts the text into a conversation. `client` is one of a fixed list, `web`, `island`, `phone`, `cli` and `discord`;
anything else, or none, is a 422. A token dictates only as the clients its kind may claim, else a 403 `wrong_client` before the
audio is read: a `web` token as `web`, a `discord` token as `discord`, a `script` token (the island, the phone) as `island` or `phone`,
a `cli` token as `cli`, `island` or `phone`, a `console` token as none. Clara still answers in text.

- **Which conversation.** `&conversation=<id>` if given (it must exist, a 404, and not be archived, a 409; both are checked before the
  audio is transcribed), else the client's **current dictation conversation**, else a new one is made for the client (below). Any
  client may dictate into any conversation. Dictating into an explicit conversation does not make it the client's current one.
- **Automatic sending** (`auto_send`, a setting per client, **off** by default). Off: the answer is `{"text", "seconds",
  "conversation", "sent": false}`, nothing is sent and the client puts the text in its box for you to read and send. On: the text is sent at once
  as a message, in a Run like a chat with `keep_running`, so it goes on with the phone's screen locked; the answer is `{..., "sent":
  true, "running": true, "turn": <id>}` and a client that wants to watch follows `GET /v1/conversations/{id}/run` (`?turn=<id>`). If Clara is
  already answering in that conversation the answer is a 409 `Clara is already answering`, before the audio is transcribed (not for `discord`,
  whose message waits its turn). The turn is the one a typed message makes (same
  request, same mode and packs of the conversation), labelled with the client's name, and a failure to start it is the chat's own error.
  The word *approval* stays for Clara's tool requests: this setting is not one.
- **Silence** (an empty transcript; the worker drops every segment Whisper rates above 0.6 `no_speech_prob`, so room noise gives this and not a hallucinated word) answers 200 with `text: ""` and `sent: false`: no message is sent and no conversation is made or tainted.
- **A dictation conversation is tainted, for good.** The first dictation into a conversation, new or existing, taints it (source
  `dictation`; the existing mechanism, and nothing lifts it: a conversation does not become untainted, and the old `/tainted off` switch
  no longer exists). Tainted means the rule for a tainted turn: the `(if tainted)` verdict of the conversation's mode decides each call,
  so with the built-in default mode every outside write (mail, Drive, GitHub...) asks you even with automatic sending on, facts it writes are
  kept unconfirmed (hidden until confirmed), and files written after an untrusted read carry the `tainted` mark. The conversation list and `GET /v1/conversations/{id}` carry `dictation:
  true` for such a conversation. **No approval by voice:** the dictation routes never touch approvals. A dictated message never answers a
  request of Clara; an automatically sent turn that needs one waits as a chat does (`CLARA_APPROVAL_WAIT`) and the card reaches your clients as ever.
- **The new dictation conversation** (`POST /v1/dictation/clients/{client}/conversation`, any token, answers 201 `{"conversation",
  "title"}`): a normal conversation (no project, no automation) titled `Dictation · <client> · <D Mon HH:MM>` (server time; rename
  it like any title: the automatic title never replaces it), with the client's mode and packs, tainted, and the target of the dictations
  that follow from that client. The previous one is left as it is. A dictation with no current conversation makes one the same way.
  Deleting a conversation clears the client's current one; an archived current one is replaced by a new one at the next dictation.
- **The settings of a client** (`GET /v1/dictation/clients`, the five with their defaults; `GET /v1/dictation/clients/{client}`;
  `PUT /v1/dictation/clients/{client}` with any of `auto_send`, `mode` and `packs`): `{client, conversation, auto_send, mode, packs}`.
  `mode` is the approval mode a new dictation conversation of the client starts with (`null`: the default mode, which is also
  what a client falls back to when its mode is deleted: the mode's deletion counts these clients as `dictation_clients`, listed in the 409 and
  sent back with the other numbers when there are any); `packs` are chat packs, and an empty list means the packs a new conversation
  starts with. **Changing them takes a token that may answer every request** (approval scope `all`), because turning on automatic sending is an
  answer given in advance; a script (`none`) and the Discord bot (`safe`) get a 403 but can dictate. The table is `dictation_clients` (migration 0039).
- **The terminal** (`/dictate`, client `cli`) and **Discord** (voice messages, client `discord`) are described under `clara-chat` and
  `clara-discord`; the web site's button and page are in *On the web site*, the **Dictation** rows of its table of pages. **Not built yet:**
  the phone and island apps.

## 14. Settings

### Environment (`/etc/clara/clara.env`, non-secret only)

| Setting | Default | Meaning |
| --- | --- | --- |
| `CLARA_DATA_DIR` | `/var/lib/clara` (or systemd's `STATE_DIRECTORY`) | Database, backups, logs, run files |
| `CLARA_PORT` | 8765 | The local port (127.0.0.1 only) |
| `CLARA_TIMEZONE` | the machine's | Your zone (IANA name) |
| `CLARA_PERSONA_FILE` | the shipped persona | Clara's fixed system prompt |
| `CLARA_DEFAULT_MODE_FILE` | `/etc/clara/default-mode.toml` | The default mode, a TOML file read at start (owned by root; missing: the built-in copy and the alert `default_mode_file`; invalid: the server does not start) |
| `CLARA_DEBUG` | false | Serve `/docs` and the OpenAPI file |
| `CLARA_SECRET_KEY_FILE` | the `clara-secret-key` credential | File holding the secrets key |
| `CLARA_SECRET_KEY` | — | The secrets key itself (environment only, never in `.env`) |
| `CLARA_CHECK_PERMISSIONS` | true | Refuse to start with files others can read |
| `CLARA_OLLAMA_HOSTS` | `local=http://127.0.0.1:11434` | Local Ollama hosts, `id=url,…` |
| `CLARA_OLLAMA_CONTEXT` | 32768 | Context window asked of local models |
| `CLARA_CLOUD_HOST` | `https://ollama.com` | Ollama cloud |
| `CLARA_GEMINI_HOST`, `CLARA_DEEPSEEK_HOST`, `CLARA_MISTRAL_HOST` | the providers' API addresses | Hosted providers |
| `CLARA_OPENCODE_GO_HOST` | `https://opencode.ai/inference/go` | OpenCode Go (Clara adds `/openai/v1` for chat and `/v1/models` for the list) |
| `CLARA_CLOUD_CONTEXT`, `CLARA_GEMINI_CONTEXT`, `CLARA_DEEPSEEK_CONTEXT`, `CLARA_MISTRAL_CONTEXT`, `CLARA_OPENCODE_GO_CONTEXT` | per provider | Context window assumed when the provider does not say (for OpenCode Go: when models.dev does not either, and `opencode_go_windows` names no window for the model) |
| `CLARA_DEEPSEEK_THINKING` | true | Use DeepSeek's thinking mode |
| `CLARA_HISTORY_TURNS` | 20 | Turns of history sent at most |
| `CLARA_MAX_TOOL_ROUNDS` | 20 | Tool rounds per answer |
| `CLARA_CHAT_SLOTS` | 2 | Model calls at once for chats |
| `CLARA_BACKGROUND_SLOTS` | 1 | Model calls at once for side jobs |
| `CLARA_FIRST_TOKEN_TIMEOUT` | 300 | Seconds to the first token |
| `CLARA_IDLE_TIMEOUT` | 120 | Seconds of silence once started |
| `CLARA_ANSWER_BUDGET` | 900 | Seconds of model time per answer |
| `CLARA_CLIENT_TOOL_TIMEOUT` | 900 | Seconds a client has to return client-side tool results |
| `CLARA_COMPACT_PERCENT` | 80 | Compact past this share of the window (0: never by share) |
| `CLARA_COMPACT_TOKENS` | 40000 | …or past this many tokens (0: never by count) |
| `CLARA_KEEP_RECENT_TURNS` | 2 | Turns kept whole when compacting |
| `CLARA_PURGE_SUMMARISED` | false | Delete messages once summarised |
| `CLARA_FACTS_TOKEN_BUDGET` | 2000 | Tokens of facts in a prompt |
| `CLARA_SCOPE_FACTS_TOKEN_BUDGET` | 1000 | Tokens of the facts of a project, and again of an automation, in a prompt |
| `CLARA_APPROVAL_WAIT` | 3600 | Seconds a streamed chat waits for an approval after Clara's answer, before it gives up waiting (the request stays valid 24 h) |
| `CLARA_APPROVAL_EXPIRE` | 86400 | Seconds before a request expires |
| `CLARA_NOTIFY_LONG_TURN` | 120 | Notify when an answer took longer (0: never) |
| `CLARA_REMINDER_AI_TIMEOUT` | 60 | Seconds the model has to word a reminder (0: stored text) |
| `CLARA_TASK_MAX_REMINDERS` | 10 | Reminders per task |
| `CLARA_INCOGNITO_HOURS` | 24 | Idle hours before an incognito conversation is deleted |
| `CLARA_WORKSPACE` | `<data>/workspace` | The workspace |
| `CLARA_WORKSPACE_MAX_SIZE` | 5g | Workspace size limit |
| `CLARA_WORKSPACE_MAX_FILE` | 100m | One file's limit |
| `CLARA_RUN` | auto | `auto`: scripts when the sandbox is ready; `off` |
| `CLARA_PODMAN` | podman | The Podman binary |
| `CLARA_SANDBOX_IMAGE` | `localhost/clara-sandbox:latest` | Script image (a release pins its own) |
| `CLARA_RUN_TIMEOUT` | 120 | Default seconds per run |
| `CLARA_RUN_MAX_TIMEOUT` | 900 | Longest run allowed |
| `CLARA_RUN_MEMORY` | 1g | Memory per run |
| `CLARA_RUN_CPUS` | 2 | CPUs per run |
| `CLARA_RUN_PIDS` | 256 | Processes per run |
| `CLARA_RUN_SLOTS` | 2 | Runs at once |
| `CLARA_RUN_OUTPUT` | 64k | Output given to the model |
| `CLARA_PROJECT_MAX_CHARS` | 20000000 | Text of one project |
| `CLARA_PROJECT_MAX_FILES` | 5000 | Files of one project |
| `CLARA_PROJECT_INLINE_PERCENT` | 40 | A project under this share of the window goes whole in the prompt |
| `CLARA_PROJECT_INLINE_TOKENS` | 20000 | …and under this many tokens |
| `CLARA_VAULT_PATH` | — | Your Obsidian vault (a git clone) |
| `CLARA_VAULT_PUSH` | true | Push the vault after changes |
| `CLARA_VAULT_PULL_SECONDS` | 30 | Pull interval (0: never) |
| `CLARA_DAY_DIGEST_CHARS` | 60000 | Most characters `day_conversations` gives (and at most a fifth of the model's window) |
| `CLARA_WAITING_REMIND_AT` | 09:00 | When an automation run still waiting for your answer is reminded (HH:MM, after three hours at least) |
| `CLARA_SEARXNG_URL` | `http://127.0.0.1:8888` | SearXNG |
| `CLARA_FETCH_MAX_SIZE` | 2m | Largest page fetched |
| `CLARA_PUBLIC_URL` | the Tailscale address | Your `https://` address, for Google's redirect |
| `CLARA_GOOGLE_CLIENT_ID` | — | Google OAuth client (web application) |
| `CLARA_GOOGLE_PROJECT_NUMBER` | — | Unused (the Drive Picker is gone); still accepted, removed in the next release |
| `CLARA_MAIL_POLL_SECONDS` | `120` | How often the inbox is looked at for new-mail notifications; `0` never; 30 at least |
| `CLARA_GITHUB_POLL_SECONDS` | `120` | How often the added repositories are looked at for automations on pull requests and pushes (only while one waits for them); `0` never; 30 at least |
| `CLARA_SCHOOL_POLL_SECONDS` | `900` | How often Moodle and Auriga are looked at for automations on school events (only while one waits for them, only a connected site whose sign-in works); `0` never; 60 at least |
| `CLARA_FEEDS_POLL_SECONDS` | `1800` | How often the feeds you follow are looked at for automations on their new items (only while one waits for them, one feed at a time); `0` never; 60 at least |
| `CLARA_TAILSCALE` | serve | `serve` or `off` |
| `CLARA_TAILSCALE_PORT` | 443 | 443, 8443 or 10000 |
| `CLARA_TAILSCALE_BIN` | tailscale | The tailscale binary |
| `CLARA_EVENTS` | off | `off` or `on`: `on` starts the events door, a second listener for events from the internet (*Event sources*), and publishes it with Tailscale Funnel when `CLARA_TAILSCALE` is `serve` (nothing is published with `off` there; the listener then answers on 127.0.0.1 only) |
| `CLARA_EVENTS_PORT` | 8443 | The public port of Funnel for the events door: 8443 or 10000, and not `CLARA_TAILSCALE_PORT` |
| `CLARA_EVENTS_LOCAL_PORT` | 8766 | Where the events listener answers, on 127.0.0.1; not `CLARA_PORT` |
| `CLARA_TRAFFIC_LOG_DAYS` | 7 | Days of traffic log (0: none) |
| `CLARA_BACKUP_DIR` | `<data>/backups` | Local backups |
| `CLARA_BACKUP_TIME` | 03:30 | Nightly backup time (your zone) |
| `CLARA_BACKUP_KEEP_DAILY` | 14 | Daily backups kept |
| `CLARA_BACKUP_KEEP_WEEKLY` | 8 | Weekly backups kept |
| `CLARA_RESTIC_REPOSITORY` | — | Remote copy (restic `sftp:` or `rest:`) |
| `CLARA_RESTIC_BIN` | restic | The restic binary |
| `CLARA_RELEASE_REPO` | — | `owner/name` of the GitHub releases |
| `CLARA_RELEASES_DIR` | `/opt/clara/releases` | Installed releases (`current` is next to it) |
| `CLARA_RELEASE_PUBKEY` | — | Ed25519 public key (base64): releases must then be signed |
| `CLARA_DRAIN_SECONDS` | 120 | Longest drain at stop |
| `CLARA_DISK_ALERT_PERCENT` | 85 | Disk alert threshold |
| `CLARA_LATE_ALERT_SECONDS` | 300 | Lateness that raises an alert |
| `CLARA_DISCORD_EXPECTED` | false | Alert when the Discord bot stops checking in |
| `CLARA_DISCORD_AUTOSTART` | false | Start the Discord bot with the server (and expect it) |
| `CLARA_RETENTION_DAYS` | 400 | Usage rows and audit lines |
| `CLARA_EVENTS_MAX_DAYS` | 90 | Longest an event is kept |
| `CLARA_ENV_FILE` | `.env` | The settings file read at start |

Sizes accept `k`, `m` and `g`. A wrong value stops the start with the list of every problem found.

### Runtime settings (changed while Clara runs: console, Admin page)

Every value is checked once, when it is saved, whichever way it comes (the Admin page, `PUT /v1/admin/settings/{key}`, a console command such as
`/upkeep`), and a refusal names the setting and the rule (a model or a size gives an example too). A model (`default_model`, `upkeep_model`, `fallbacks`, `reader_model`) is
written `provider:model` with both parts filled, or empty where empty means « the default »; a list, `null` and a half-written model are refused.

| Setting | Meaning |
| --- | --- |
| `default_model` | The model that answers when a conversation has none of its own |
| `upkeep_model` | The model for titles and summaries (empty: the default model) |
| `fallbacks` | Models asked in turn when the one answering fails |
| `providers_enabled` | Providers that may be used (local Ollama hosts are enabled at first) |
| `opencode_go_windows` | The context window of OpenCode Go models, written `model=tokens` pairs separated by commas (`deepseek-v4-pro=1000000`; empty: none). It beats models.dev and `CLARA_OPENCODE_GO_CONTEXT`, and a model it names is not shown as assumed. A pair that is not a model name and a positive whole number of tokens (up to 12 digits), or a model named twice, is refused when it is saved, and the refusal names it. On the Admin page the value is a JSON text: `"deepseek-v4-pro=1000000"` |
| `reader` | The quarantined reader (on): web pages, search results, mail, attachments and files that came from outside are read by a model with no tools and no memory, and the conversation gets only its checked report |
| `reader_model` | The model of the quarantined reader, written `provider:model` with both parts filled (empty: the model of titles and summaries); anything else is refused when it is saved |
| `reader_max_chars` | Characters of a text the quarantined reader reads, the rest is cut and the report says so (40,000; a whole number from 1,000 to 400,000, else refused when it is saved) |
| `goal_turns` | Turns a `/goal` may take before it pauses (10; 1 to 100); a goal may set its own with `--turns` |
| `goal_minutes` | Minutes of model time a `/goal` may use before it pauses (15; 1 to 240); a goal may set its own with `--minutes` |
| `sub_agents_max` | Sub agents of one conversation that may work at the same time (5; 1 to 20). How deep they go inside one another is fixed in the code at 3 levels: no setting changes it |
| `approve_all_minutes` | Minutes an **Approve all next** button stays on after it is pressed (30; 1 to 1,440) |
| `folder_budget` | Bytes of file content Clara may read from a folder opened in a web chat, per grant (1,000,000; 0 to 100,000,000) |
| `folder_budget_max` | The most a folder grant's budget may be raised to, in bytes (16,000,000; 1 to 100,000,000) |
| `automation_keep_days` | Days after its last message at which the conversation of an automation's run (one with a conversation for each run) is deleted, added to `automation_keep_hours` (0 and 0: no age limit; 0 to 3,650) |
| `automation_keep_hours` | Hours added to `automation_keep_days` (0; 0 to 8,760) |
| `automation_keep_last` | How many of the latest conversations of each automation's runs are kept (0: no count limit; 0 to 10,000) |
| `debug_until` | The debug content log's end (empty: off) |
| `sandbox_image` | The sandbox image pinned by the last release (empty: `CLARA_SANDBOX_IMAGE`) |
| `hidden_tools` | Tools not offered to some clients: `{client: [tool, …]}` |
| `discord_routes` | Where Discord posts each kind of message: `{category: notification\|general\|alerts\|off}`; a category not named keeps its default |
| `dictation_model` | The speech model of dictation, a faster-whisper name (`small`; letters, digits, dots, dashes, underscores). Another one must be fetched with `/dictation fetch-model` first |
| `dictation_language` | The language spoken in a dictation (`fr`; two or three lowercase letters, empty detects it; a request may say its own) |
| `dictation_max_seconds` | The longest dictation, in seconds of decoded audio (300; 5 to 3,600) |
| `dictation_max_bytes` | The biggest audio a dictation may send, counted as it arrives (30,000,000; 100,000 to 100,000,000) |
| `dictation_timeout` | Seconds a transcription may take before its process is killed (300; 10 to 3,600) |
| `dictation_memory_mb` | The address space the transcribing process may use, in MB (4,096; 2,048 to 65,536) |
| `mail_notify` | Notify you of new mail in the inbox of a connected mailbox (off) |
| `mail_notify_senders` | Only for senders whose name or address contains one of these words (empty: all) |

### Secrets (encrypted store: `clara secrets set <name>`, the Admin page)

| Name | Purpose |
| --- | --- |
| `ollama_api_key` | Ollama cloud API key (provider `cloud`) |
| `gemini_api_key` | Google Gemini API key |
| `deepseek_api_key` | DeepSeek API key |
| `mistral_api_key` | Mistral API key |
| `opencode_go_api_key` | OpenCode Go API key |
| `brave_api_key` | Brave Search API key (set on the Admin page, Secrets tab) |
| `github_token` | GitHub fine-grained personal access token (set from the Connections page) |
| `google_client_secret` | Google OAuth client secret (Drive and Gmail) |
| `google_refresh_token` | Google refresh token (set by connecting Drive, never by hand) |
| `gmail_refresh_token` | Gmail refresh token (set by connecting Gmail, never by hand) |
| `moodle_token` | Moodle token (set by the Moodle sign-in on the Connections page or `clara moodle connect`, not by hand) |
| `auriga_refresh_token` | Auriga refresh token (set by the Auriga sign-in on the Connections page or `clara auriga connect`, not by hand) |
| `auriga_email` | The school email to sign in to Auriga again (kept only by the hidden prompt of `clara auriga connect`; never shown) |
| `auriga_password` | The school password to sign in to Auriga again (kept only by the hidden prompt of `clara auriga connect`; never shown or read back; removed by `clara auriga forget-password`) |
| `google_picker_api_key` | Unused (the Drive Picker is gone); still known, listed and unset-able, removed in the next release |
| `vault_git_token` | Token to push the vault over HTTPS |
| `restic_password` | Password of the restic repository |
| `release_token` | Optional GitHub token for release downloads |

The secret of an event source is not in this table: it is made with the source, held under `event_source_<id>`, shown once and never listed (see *Event sources*).

## 15. HTTP API

Everything is under `/v1`, needs `Authorization: Bearer <token>` (or the web cookie with `X-Clara-Web: 1`); the token's kind says
which client is calling (an `X-Clara-Client` header is ignored), and the API answers errors as `{"error": {"code": …, "message": …}}`. Streams are server-sent events with a
keep-alive every 15 s.

Every write route (`POST`, `PUT`, `PATCH`, `DELETE`) declares the approval scope it needs (`all`, `safe`, any live token, or none
for signing in and for an event source's own secret). One that declares nothing is open to a token with scope `all` only. A table
row that says « scope `all` only » names a route that refuses every other token with 403; a route may also check more in its
handler (a mode in a request, a trusted source, the kind of token).

| Route | Does |
| --- | --- |
| `GET /health` | `{"status": "ok"}`, no token |
| `POST /v1/auth/web-login` | Exchange a token for the web cookie |
| `POST /v1/auth/logout` | End the web session |
| `GET /v1/auth/me` | The calling token: name, client, approval scope |
| `POST /v1/chat/stream` | Chat, streamed (section 3); `mode` starts a new conversation in a mode (scope `all` only) |
| `POST /v1/chat` | Chat, the whole answer at once |
| `POST /v1/turns/{turn_id}/tool-results` | Results of client-side tools |
| `POST /v1/documents/extract` | The text of a document (as the chat would see it) |
| `GET /v1/conversations` | List and search conversations (`kind` chat, schedule or any: `schedule` is the shared conversation of an automation; `history=true` leaves out those of a project or automation not shown in the history; `hide=discord` (client names, separated by commas) leaves out what those clients started, the pinned ones apart; each names its `group`; a sub agent's conversation is never listed: it is reached by its id) |
| `POST /v1/conversations` | Create one (incognito, local only, model, project, `packs`, `mode`; in a project, without `packs`, it starts with the project's; `mode` needs a token that may answer everything) |
| `GET /v1/conversations/{conversation_id}/sub-agents` | The sub agents the conversation started, newest first, 50 at most (section 3, *Sub agents*), for the web side panel: `id`, `title`, `state` (`running` while a task is working, whoever sent it, else `done`, `asked` or `failed`), `report` (the start of its last report, one line of 200 characters at most), `created_at`, `updated_at`, `waiting` (its requests that wait for you) with `asking` (the first, in a few words) and `written` (workspace files and vault notes it wrote). A conversation that is not a parent gives an empty list |
| `GET /v1/conversations/{conversation_id}` | One conversation, with its context, `answering`, `tainted` (it read outside content, so its next turn starts tainted: a tool that taints ran in it, or a marked file or a script's network output was read), files, waiting approvals and `settled` (how each ended request a stored « Waiting for permission (request #N) » result names ended: its status and result); `parent` is the id of the conversation that started it when it is a sub agent's (null for any other: the same field is on every conversation the routes describe) |
| `PATCH /v1/conversations/{conversation_id}` | Rename, pin, change model or project, local only |
| `DELETE /v1/conversations/{conversation_id}` | Delete it, with its files |
| `GET /v1/conversations/{conversation_id}/messages` | Its messages (the chosen versions); a question has `shown` when a client shows other words than were sent (a skill command as typed); a user message whose `shown` starts with `Clara ran /` is the instructions of a skill Clara ran (after her `skill_run` call: not a question you asked; the web site does not draw it) |
| `GET /v1/conversations/{conversation_id}/goal` | The goal of the conversation (`goal`: its state, reason, counters; `null` if none) and whether a run works on it |
| `GET /v1/conversations/{conversation_id}/plan` | The plan Clara keeps for the conversation: `title`, `steps` (`n`, `text`, `status`, `note`, `outside`) and `updated_at`; `null` when there is none yet (404 only for a conversation that does not exist). Read only: there is no write route (pack Plan) |
| `POST /v1/conversations/{conversation_id}/goal` | What follows `/goal`, as `text`: empty shows the state, `clear` ends the goal, `resume` or flags alone add limits and resume it, anything else starts a goal and its first turn (follow it with `GET .../run`); 422 in an automation's conversation, 409 while Clara answers |
| `GET /v1/conversations/{conversation_id}/run` | Follow the answer being given in it (a kept one), from its first event; 404 when there is none |
| `DELETE /v1/conversations/{conversation_id}/run` | Stop that answer; what was said is kept, marked interrupted |
| `POST /v1/conversations/{conversation_id}/run/messages` | A message for Clara while that answer waits (a sub agent's report, an approval, the answers to `ask`): `{"message", "ref"}`, text only; `{"ok": true}`. Web tokens only (409 for any other, and 409 when the answer does not wait); 404 when nothing is answering. Clara reads it at the wait point and the same wait goes on (section 3, *A message while she waits*) |
| `POST /v1/conversations/{conversation_id}/compact` | Summarise it now |
| `POST /v1/conversations/{conversation_id}/title` | Write its title again |
| `POST /v1/conversations/{conversation_id}/version` | Choose which version of a message is shown |
| `GET /v1/conversations/{conversation_id}/files/{file_id}` | Download a file sent in it |
| `GET /v1/conversations/{conversation_id}/panel` | What the web chat's side panel shows: the workspace files Clara wrote in it (`files`: path, first and last change, size; found from the commits' `Conversation:` line, the logs of scripts left out), the vault notes she created or edited in it (`notes`: path, `action` created or edited, first and last change, size; found the same way in the vault's commits, none when there is no vault) and its QCMs with their progress |
| `POST /v1/conversations/{conversation_id}/qcm/{ref}/answer` | Answer one question of a QCM (`question` from 1, `answer`: option numbers or text): returns the progress and the `message` to send Clara; an answered question cannot be answered again (409) |
| `POST /v1/conversations/{conversation_id}/qcm/{ref}/skip` | Skip a question (no message, unless it was the last one left) |
| `POST /v1/conversations/{conversation_id}/qcm/{ref}/retry` | Start the QCM again as a new attempt (nothing happens while the current attempt has no answer) |
| `POST /v1/conversations/{conversation_id}/questions/{ask_id}` | Answer (`answers`: one `{options, other}` per question) or dismiss (`declined`) the questions `ask` is waiting on; web tokens and `script` tokens that may answer approvals, 409 when nobody waits for them any more |
| `GET /v1/questions` | The questions `ask` is waiting on, in every conversation (each with `id`, `conversation`, `questions`, their `options`, and `message` when Clara wrote one); web tokens and `script` tokens that may answer approvals |
| `GET /v1/memory/facts` | Facts of one memory (by state, search; `scope`: empty for the global memory, else `project:<id>` or `automation:<id>`), with how many are live and how many wait for you |
| `GET /v1/memory/scopes` | The projects and automations that have a memory: for each, its live facts (`facts`), how many wait for your confirmation (`waiting`) and every fact it keeps (`total`: expired and replaced ones too, which a delete removes) |
| `POST /v1/memory/facts` | Add a fact (source `you`; `scope` as above) |
| `PATCH /v1/memory/facts/{fact_id}` | Change, pin, set expiry |
| `POST /v1/memory/facts/{fact_id}/confirm` | Confirm an unconfirmed fact |
| `DELETE /v1/memory/facts/{fact_id}` | Forget it |
| `GET /v1/reminders` | Reminders to come |
| `POST /v1/reminders` | Add one |
| `DELETE /v1/reminders/{reminder_id}` | Cancel one |
| `GET /v1/deferred` | The calls Clara booked to run later: those that wait, then the latest that ended |
| `DELETE /v1/deferred/{deferred_id}` | Cancel one that still waits for its date (409 once it runs, or while a request waits for you) |
| `GET /v1/tasks` | Tasks |
| `POST /v1/tasks` | Add one |
| `GET /v1/tasks/{task_id}` | One task with its sub-tasks |
| `PATCH /v1/tasks/{task_id}` | Change one |
| `DELETE /v1/tasks/{task_id}` | Delete one |
| `GET /v1/tools` | Every tool the server can have, set up or not, with the words of its line: `label` (Discord) and `note` (web: icon, what she did, the argument that says what about) |
| `GET /v1/packs` | The special tools (packs) for a chat or an automation (`where` = `chat` or `automation`), with whether each can be used now |
| `GET /v1/automations` | The automations (each with its trigger `when` and `when_words`, its `mode` (null: its project's, else the default mode), `mode_packs` (the packs of its resolved mode), `missing_packs` (the packs holding the read tools of the events it waits for that its mode does not list), its next instant, its last run) and the kinds of event (their fields, their read tools, whether they taint); there are no `packs`, `tools` or `effective_tools` any more (2026-12-02) |
| `POST /v1/automations` | Make one: `name`, `when` (the trigger tree), `timezone`, `action`, `prompt`, `documents`, `project`, `model`, `local_only`, `per_run`, `catch_up`, `overlap`, `max_per_hour`, `max_age_hours`, `include_self`, `rerun_interrupted`, `attempts`, `announce`, `in_history`, `enabled`, `keep_days`, `keep_hours`, `keep_last` (what is left out follows its trigger); a trigger or a pattern that is wrong is a 422 saying why, and so is a field that does not exist: `packs` and `tools` are gone (2026-12-02), the body is strict, so a client that still sends them is refused, not ignored; the mode is set with `PUT /v1/automations/{automation_id}/mode` |
| `GET /v1/automations/{automation_id}` | One automation with its latest runs (`history`) |
| `PATCH /v1/automations/{automation_id}` | Change, pause or resume one (`enabled`); `when` replaces the trigger; `in_history` lists its conversations in the web history; `keep_days` with `keep_hours`, and `keep_last`, are the limits on its conversations (`null` follows the settings) |
| `POST /v1/automations/{automation_id}/run` | Run it now (not an event: not tainted; its tools are its mode's) |
| `POST /v1/automations/{automation_id}/close` | Close the run that waits for your answer, from what Clara has |
| `DELETE /v1/automations/{automation_id}` | Delete one (its runs and its memory go; the conversations they made stay, no longer grouped under it) |
| `POST /v1/automations/{automation_id}/test` | Whether its trigger holds for a stored event, a sample (`event`) or a moment (`at`, an instant), branch by branch and why (`tree`), with the message, the `mode` (its name) and its `packs`, and whether the run would be tainted; nothing is done |
| `GET /v1/automations/{automation_id}/runs` | Its runs |
| `GET /v1/trigger-events` | The events stored |
| `GET /v1/events/stream` | Live events (after your cursor; `ack=client`: the cursor moves only on `POST /v1/events/ack`) |
| `GET /v1/events` | Events you missed |
| `POST /v1/events/ack` | Move your cursor |
| `POST /v1/events/{source_id}` | An event from a program: **the one route with no API token**, also the only one the events door serves; it proves itself with the secret of that event source (`Authorization: Bearer <secret>`), or for a GitHub source with GitHub's signature (`X-Hub-Signature-256`), and nothing else opens it. 202 `{"id"}`, 200 `{"duplicate": true}` (a GitHub `ping`: 200 `{"pong": true}`; an event it ignores: 202 `{"ignored"}`); 404 for an address nobody was given, 401, 413 (64 KB), 415, 400, 422, 429 (see *Event sources*) |
| `GET /v1/event-sources` | The event sources (never their secrets), each with its `public_url` (on the events door, when it is published) |
| `POST /v1/event-sources` | Make one: `name`, `fields` (`{"state": "text", "open": "bool"}`), `trusted`; or `kind: "github"` and `repo` (`owner/name`) for a repository's webhook (no fields, never trusted); 201 with `source`, its `address`, its `public_url` and its `secret`, shown once (scope `all` only) |
| `PATCH /v1/event-sources/{source}` | `trusted` is the only thing that changes (scope `all` only; refused for a source that does not prove itself with a bearer secret); `{source}` is the id, the name or the kind |
| `DELETE /v1/event-sources/{source}` | Revoke it: the record, the secret and the events no run waits for (scope `all` only) |
| `POST /v1/event-sources/{source}/rotate` | A new secret (`source`, `address`, `public_url`, `secret`), shown once; the old one stops at once (scope `all` only) |
| `POST /v1/event-sources/{source}/fire` | An event from this machine, with your API token and no secret; the same body, answers and limits as the public route, stored and handled the same way. For a **trusted** source only a token with scope `all` (403 otherwise); a GitHub source takes none (422) |
| `GET /v1/event-sources/{source}/events` | The latest events of a source (`limit`) |
| `POST /v1/skills/preview` | `skill_md` (a pasted SKILL.md) or `zip_base64`, and `name` when the frontmatter has none: what would be added, stored nowhere: `name`, `description`, `argument_hint`, `packs` (`id`, `label`, `known`), `disable_model_invocation`, `ignored`, `files` (`path`, `size`, `kind`, `note`, `text` for a text file), `size`, `warnings`, `errors`, `can_add`, `skill_md_text`, `would_replace`, `skills_held`, `skills_max`; a problem is in `errors` with a 200, not an HTTP error (scope `all` only) |
| `POST /v1/skills` | The same body and `scope` (`"global"`, or `{"projects": [ids]}`) and `replace`: add the skill, read again; 201 with the skill, `replaced`, `warnings` and `ignored`, or 200 for a replace; 409 for a name that is taken without `replace` and for the 31st skill; 404 for an unknown project; 422 for what the preview lists in `errors` (scope `all` only) |
| `GET /v1/skills` | The skills: `?project=<id>` those of a conversation in that project, `?project=none` those of one outside any, no `project` all of them with their `projects`; any token |
| `GET /v1/skills/{name}` | One skill with `skill_md` and `files` (never their bytes); `?project=` as above, 404 when it is not visible there; any token |
| `GET /v1/skills/{name}/status` | The packs the skill needs and whether each is `on` and `available` in `?conversation=<id>` (or in a new conversation of `?project=<id>`); any token |
| `DELETE /v1/skills/{name}` | Remove a skill with its files (scope `all` only) |
| `GET /v1/commands` | The commands you can type in a conversation in `?project=<id>` or `?project=none` (required): `{"commands": [...]}`, one row each, by name: `name`, `kind` (`skill` or `builtin`), `argument_hint`, `description`, and for a skill also `scope` (`global` or `projects`) and `projects` (the ids it is reserved for), as `GET /v1/skills` says them. The skills visible to that project and the built-in commands (`goal`, a reserved name); a skill stored under a built-in's name is left out. The web box reads it; any token |
| `GET /v1/feeds` | The feeds you follow (id, `url`, `title`, `added_at`, `checked_at`, `error`, `today`, `watching_since`), with `limit` (50) and `poll_seconds`; any token |
| `POST /v1/feeds/find` | `url`: the address of a feed or of a page; the feed found, `{feed_url, title, items: [{title, link, published}]}` (the first 5), nothing stored; a 422 says why there is none, in fixed words (scope `all` only: the server fetches the address) |
| `POST /v1/feeds` | `url`: add the feed (it is found again and its own address stored); 201 `{feed}`; 409 for a feed you follow already and for the 51st (scope `all` only) |
| `DELETE /v1/feeds/{feed_id}` | Stop following a feed; its place goes, the events it made stay their 30 days (scope `all` only) |
| `POST /v1/notifications` | Notify yourself |
| `GET /v1/notifications` | The Notifications tab: newest first, each with `category`, `category_label`, `read`; `limit` (100, up to 500), `before=<id>`; also `more` and `unread` |
| `GET /v1/notifications/unread` | How many you have not read |
| `POST /v1/notifications/{notification_id}/read` | You saw this one (any token; 404 if it is not for this client) |
| `POST /v1/notifications/read` | All read (any token), up to `up_to` when given |
| `GET /v1/projects` | Projects |
| `POST /v1/projects` | Create one (`packs`: the special tools its new conversations start with, web search by default) |
| `GET /v1/projects/{project_id}` | One, with its files and sources |
| `PATCH /v1/projects/{project_id}` | Change name, description, instructions, `packs`, pin; `in_history` lists its conversations in the web history |
| `DELETE /v1/projects/{project_id}` | Delete one |
| `POST /v1/projects/{project_id}/files` | Upload files or archives (multipart) |
| `DELETE /v1/projects/{project_id}/files` | Remove files |
| `GET /v1/projects/{project_id}/file` | Read one file |
| `POST /v1/projects/{project_id}/github` | Add a GitHub repository snapshot |
| `POST /v1/projects/{project_id}/sources/{source_id}/sync` | Sync it again |
| `DELETE /v1/projects/{project_id}/sources/{source_id}` | Remove it |
| `GET /v1/modes` | The default mode, the modes you made (with what uses each) and what a page needs: the tools with their classes and packs, the action classes, the packs |
| `POST /v1/modes` | Make a mode: `name`, `packs`, `verdicts` (scope `all` only) |
| `GET /v1/modes/{name}` | One mode (`default` too): its packs, its lines, what uses it, and the verdict of every tool and class under it (`effective`, with the line that gives it, whether the default mode does, the tool's `pack` and `shown`) |
| `PUT /v1/modes/{name}` | Replace its packs and/or all its lines (scope `all` only; 422 for the default mode, which is a file) |
| `DELETE /v1/modes/{name}` | Delete it, with the numbers of what uses it as query parameters (`conversations`, `automation_conversations`, `automations`, `projects`): 409 `needs_confirmation` with the current numbers when they differ; all of it then follows the default mode (scope `all` only) |
| `PUT /v1/modes/{name}/verdicts` | Set one line: `tool`, `class`, `target`, `verdict`, `tainted` (scope `all` only) |
| `DELETE /v1/modes/{name}/verdicts` | Remove the line of that `tool`, `class` and `target` (query parameters; scope `all` only) |
| `POST /v1/modes/test` | Which line decides this call: the tool, its arguments, the situation, `tainted`, `local_only` and a `mode`; gives the action, the effect, the mode and the line, the verdicts, what raised it and `ignored_pack` |
| `GET /v1/conversations/{conversation_id}/mode` | The mode a conversation runs in, its own mode, where it comes from (`own`, `automation`, `project`, `default`), what it would follow, and the packs of that mode |
| `PUT /v1/conversations/{conversation_id}/mode` | Its own mode (`null`: follow); in an automation's conversation the mode's packs are switched on at once, in a chat or a sub agent's none (scope `all` only) |
| `PUT /v1/projects/{project_id}/mode` | The mode the project's conversations follow (`null`: the default mode; scope `all` only) |
| `PUT /v1/automations/{automation_id}/mode` | The mode of an automation's runs (`null`: its project's, else the default mode; scope `all` only) |
| `GET /v1/approvals` | Approval requests (by status); the requests of a web chat's folder that name a hidden or ignored file are listed for web tokens only; a local-only request is not listed for the Discord token; a request the token may not answer is not listed for it |
| `POST /v1/approvals/{approval_id}/decide` | Answer one |
| `POST /v1/approvals/{approval_id}/grant` | **Approve all next** on a waiting request: allow it, and the next calls of its tool that would ask in its conversation, for `approve_all_minutes` (web tokens only; no body) |
| `GET /v1/conversations/{conversation_id}/grants` | The grants on, with calls used and time left, and the ones that ended since the last time the page asked |
| `DELETE /v1/conversations/{conversation_id}/grants` | Stop every grant of the conversation |
| `GET /v1/audit` | The audit log |
| `GET /v1/models` | What a model picker shows |
| `GET /v1/admin/providers` | Providers |
| `PUT /v1/admin/providers/{provider_id}` | Enable or disable one (scope `all` only) |
| `POST /v1/admin/providers/{provider_id}/check` | Check one |
| `GET /v1/admin/models` | The catalogue (`refresh=true` to list again); each model has a `fit` (`works`: true, false, or null when unknown; `why`) |
| `PATCH /v1/admin/models` | Show or hide models in pickers (scope `all` only) |
| `PUT /v1/admin/models/default` | The default model (scope `all` only) |
| `PUT /v1/admin/models/upkeep` | The side-jobs model (scope `all` only) |
| `PUT /v1/admin/models/fallbacks` | The fallback list (scope `all` only) |
| `GET /v1/admin/status` | Status (section 13) |
| `GET /v1/admin/tokens` | Tokens |
| `POST /v1/admin/tokens` | Create one (the secret is shown once; scope `all` only) |
| `PATCH /v1/admin/tokens/{name}` | Change its approval scope (scope `all` only) |
| `DELETE /v1/admin/tokens/{name}` | Revoke it (not the one you are using; scope `all` only) |
| `GET /v1/admin/secrets` | Secrets: set or not, and when, never values; each with its `group` (Model providers, Web search, GitHub, Google, Vault and backups, Other), a `link` to the page of its provider where its value is made (or to the Connections page, for the refresh tokens), and whether it is `settable` by hand |
| `PUT /v1/admin/secrets/{name}` | Set one (scope `all` only) |
| `DELETE /v1/admin/secrets/{name}` | Remove one (scope `all` only) |
| `GET /v1/admin/settings` | Runtime settings |
| `PUT /v1/admin/settings/{key}` | Change one (scope `all` only) |
| `POST /v1/admin/debug` | The debug content log on (one hour) or off (scope `all` only) |
| `GET /v1/admin/commands` | The console commands |
| `POST /v1/admin/command` | Run a console command |
| `GET /v1/admin/usage` | Usage statistics |
| `GET /v1/admin/usage/history` | The last model calls |
| `GET /v1/admin/logs/stream` | The live log (server-sent events): the last lines, then each new one; `source` (`all`, `app`, `traffic`) and `level` (`INFO`, `WARNING`, `ERROR`, a minimum) |
| `POST /v1/admin/stop` | Stop (graceful, or `now`; scope `all` only) |
| `POST /v1/admin/restart` | Restart through the launcher (scope `all` only) |
| `GET /v1/admin/backups` | Backups |
| `POST /v1/admin/backups` | Back up now (scope `all` only) |
| `GET /v1/admin/releases` | Releases and the updater's state |
| `POST /v1/admin/update` | Install a release (scope `all` only) |
| `GET /v1/admin/alerts` | Active and recent alerts |
| `GET /v1/admin/discord` | The Discord page: the bot's state, its channels, the category routes, the last test, and the mirror (conversations in Discord, a stop and its reason) |
| `POST /v1/admin/discord/resume` | Start the Discord mirror again after it stopped at a Discord limit |
| `GET /v1/discord/sync` | The bot's: the places, the conversations changed since a revision, the threads to remove (the Discord client only) |
| `POST /v1/discord/report` | The bot's: the places, threads and messages it made, and what stopped it (the Discord client only) |
| `GET /v1/discord/live` | The bot's: the answers being written in mirrored conversations, as they come (the Discord client only, server-sent events) |
| `POST /v1/discord/event` | The bot's: a thread archived or deleted, a forum deleted, a question edited, on Discord (the Discord client only) |
| `POST /v1/admin/discord/test` | Post a test message in one channel (`general`, `notification`, `approval`, `alerts`) |
| `POST /v1/clients/heartbeat` | A client says it is alive (the Discord bot also says its name, the channels it sees and how a test went) |
| `GET /v1/workspace` | Workspace status |
| `GET /v1/workspace/tree` | The tree |
| `GET /v1/workspace/file` | Read a file |
| `PUT /v1/workspace/file` | Write a file (committed) |
| `DELETE /v1/workspace/file` | Delete a file or folder (committed) |
| `POST /v1/workspace/upload` | Upload files (multipart) |
| `GET /v1/workspace/log` | The git log |
| `GET /v1/workspace/commits/{commit}` | One commit's diff |
| `POST /v1/workspace/undo` | Revert the last change, or a commit |
| `GET /v1/workspace/runs` | Script runs |
| `GET /v1/workspace/provenance` | The files that came from outside or were written after untrusted content, and whether you trusted each |
| `POST /v1/workspace/trust` | Trust a marked file (or every marked file of a folder) as it is now (a token that may answer every request) |
| `DELETE /v1/workspace/trust` | Take your trust back |
| `GET /v1/retention/preview` | How many conversations the next pass would delete for limits not saved: the runtime settings as given, or with `kind` and `id` one automation's own (`keep_days`, `keep_hours`, `keep_last`; what is left out follows the setting). Nothing is deleted |
| `POST /v1/dictation` | The audio as the body, with `?client=` (`web`, `island`, `phone`, `cli` or `discord`; one the token's kind may not claim is a 403) and optionally `&conversation=` and `&language=`: the text goes into a conversation and the conversation is tainted; with the client's `auto_send` on it is sent at once in a Run (`{"text", "seconds", "conversation", "sent", "running"}`), else it is only returned (`"sent": false`); see *Dictation into a conversation, per client* |
| `GET /v1/dictation/clients` | The five clients' dictation settings: `{client, conversation, auto_send, mode, packs}` |
| `GET /v1/dictation/clients/{client}` | One client's dictation settings |
| `PUT /v1/dictation/clients/{client}` | Change `auto_send`, `mode` and/or `packs` (a token that may answer every request) |
| `POST /v1/dictation/clients/{client}/conversation` | Make a new dictation conversation for the client (tainted, with its mode and packs) and make it the client's current one: `{"conversation", "title"}` |
| `POST /v1/dictation/transcribe` | The audio as the body (`audio/*` or `application/octet-stream`; optional `?language=fr`, or `auto`): returns `{"text", "seconds"}`. One at a time (a second one gets a 429 at once); see *Voice dictation* |
| `GET /v1/connections` | GitHub, Drive, Gmail, Moodle and Auriga: state, repositories (with since when automations look at each); for Drive, whether the connection has the old narrow permission (`old_scope`); the mail notification settings; the school poll interval (`school.poll_seconds`) |
| `PUT /v1/connections/github` | Set the GitHub token (scope `all` only) |
| `DELETE /v1/connections/github` | Forget it (scope `all` only) |
| `POST /v1/connections/github/repos` | Add a repository (scope `all` only) |
| `DELETE /v1/connections/resources/{resource_id}` | Remove a repository (scope `all` only) |
| `POST /v1/connections/google/start` | Start the Google consent (web session only) (scope `all` only) |
| `GET /v1/connections/google/callback` | Google's redirect (forwards to the site; no token, does nothing else) |
| `POST /v1/connections/google/finish` | Exchange the code; returns the Google address (scope `all` only) |
| `POST /v1/connections/google/confirm` | Attach that account (scope `all` only) |
| `DELETE /v1/connections/google` | Disconnect (revoke at Google) (scope `all` only) |
| `POST /v1/connections/mail/{mailbox}/start` | Start the Gmail consent (web session only) (scope `all` only) |
| `POST /v1/connections/mail/{mailbox}/finish` | Exchange the code and prove the mailbox is reachable; returns its address (scope `all` only) |
| `POST /v1/connections/mail/{mailbox}/confirm` | Attach that mailbox (scope `all` only) |
| `DELETE /v1/connections/mail/{mailbox}` | Disconnect (revoked at Google) (scope `all` only) |
| `POST /v1/connections/moodle/start` | The address of Moodle's mobile sign-in page, to open signed in to Moodle (scope `all` only) |
| `PUT /v1/connections/moodle` | Paste the `moodlemobile://token=…` link: the token is kept only if Moodle accepts it; returns the account (scope `all` only) |
| `DELETE /v1/connections/moodle` | Forget the Moodle token (scope `all` only) |
| `POST /v1/connections/auriga/start` | Start the Auriga sign-in (web session only): the Keycloak address and the `state` to finish with (scope `all` only) |
| `POST /v1/connections/auriga/finish` | Paste the address of the page after the sign-in: swaps the code, proves the API answers, keeps the refresh token; returns the account, whether the token is an offline one and when the sign-in lapses (`lapses`) (scope `all` only) |
| `DELETE /v1/connections/auriga` | Forget the Auriga token and the school password, if one is kept (scope `all` only) |
| `GET /v1/vault` | Vault status |
| `GET /v1/vault/notes` | The notes |
| `GET /v1/vault/search` | Search |
| `GET /v1/vault/note` | Read a note |
| `POST /v1/vault/sync` | Pull and push now |
| `POST /v1/vault/reindex` | Rebuild the search index |

The web site itself is served at `/` (with `/assets/…`).

## 16. Limits

| What | Limit |
| --- | --- |
| Message | 2,000,000 characters |
| Attachments per message | 4 files and 34 MB in all; pictures 8 MB, animations 30 MB (6 frames shown), documents 30 MB; 150,000 characters of document text per message; 12 pictures shown per message |
| Files kept per conversation | 20 |
| Fact | 300 characters; category 32; 100 live facts per project or automation, 20 of them waiting for your confirmation |
| Reminders | 200; 500 characters each |
| Booked calls | 50 waiting; a date from one minute to 366 days ahead; arguments 64,000 characters, and the whole request (the call and its arguments) at most 24,000, or the call is not booked; kept 30 days once ended |
| Tasks | 1,000 in all, 200 open, 50 sub-tasks each, 10 reminders each |
| Automations | 150; a name of 100 characters; a prompt of 20,000 characters; documents 150,000 characters; a trigger of 40 nodes in 6 levels; a filter of 10 fields with 5 conditions each, a pattern of 500 characters; 20 runs an hour each by default (1 to 600); 500 runs waiting each for events, 31 for instants; 2 automations running at once; events kept 30 days |
| Event sources | 50; a name of 30 characters; 12 fields; a body of 64 KB (a GitHub push above it is a 413); a text field 2,000 characters, a title 300, an actor 200, a key 200; an `occurred_at` at most a day ahead; 60 events a minute, 1,000 waiting for a run and 5,000 kept, for each source; 10 wrong secrets or signatures in a minute block that source for a minute. The events door: 64 connections or requests at once, a request deadline of 15 seconds, headers of 16 KB, idle connections kept 2 seconds |
| Skills | 30; 1 MB in all each (`SKILL.md` and the other files, counted as unpacked), `SKILL.md` 100 KB, 50 files, a path of 200 characters, a description of 1,024 characters and an argument hint of 200, a name of 40 characters; an archive of 1.4 MB and 1,000 entries; a skill reserved for 50 projects at most; a command expands to 120,000 bytes at most |
| Automation conversations kept | `automation_keep_days` 0 to 3,650, `automation_keep_hours` 0 to 8,760, `automation_keep_last` 0 to 10,000 (0: no limit), and the same three on an automation |
| Approval requests waiting per conversation | 10 |
| Sub agents | 5 at the same time per conversation (`sub_agents_max`, 1 to 20); 3 levels deep, fixed in the code; a report is cut at 20,000 characters |
| Notifications | 3 per turn from Clara; 10 a minute from clients |
| Event text | 2,000 characters (6,000 for what an automation or `discord_say` says in `#general`; the bot splits it into messages of 2,000, Discord's limit); title 100 |
| Forms | QCM: 20 questions, 2 to 10 options, 4,000 characters for a typed answer. `ask`: 3 calls per answer, 4 questions, 2 to 4 options, a 12-character header, a message of 2,000 characters |
| Projects | 90 MB and 1,000 files per upload; `CLARA_PROJECT_MAX_CHARS`, `CLARA_PROJECT_MAX_FILES`; a file over 30 MB in an archive is skipped; 600 MB unpacked per archive; GitHub archives 300 MB |
| Workspace | `CLARA_WORKSPACE_MAX_SIZE`, `CLARA_WORKSPACE_MAX_FILE`; reads 1,000 lines at once; 80 search matches |
| Vault note | 400,000 characters; 20 search results |
| Special tools | `day_conversations` `CLARA_DAY_DIGEST_CHARS`; `files_created` 60 files a page; `daily_notes` 31 days; 31 instants looked at in a pass |
| GitHub and Drive files | 30 MB read; 1,000,000 characters written |
| GitHub events | 300 pull requests and the first 100 branches looked at in a poll, 10 commits listed in a push event |
| Mail | a search lists 25 messages at most; 20 recipients, a subject of 300 and a text of 6,000 characters, 5 attachments, 5 emails per answer; a label's name 100 characters; an attachment over 25 MB is not fetched and one over 10 MB is not parsed for text |
| Web page | `CLARA_FETCH_MAX_SIZE`; 5 redirects; 40 links listed |
| Dictation | audio 30 MB (`dictation_max_bytes`, up to 100 MB), 300 s of decoded audio (`dictation_max_seconds`), 300 s to transcribe (`dictation_timeout`), 2 minutes to receive the audio, one dictation at a time |
| Request bodies | see section 12 |
