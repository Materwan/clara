# TypeScript pages

Part: Island. Map of this slice: [codebase-map.md](../codebase-map.md).

## Findings

### ITS-1 [high] [security] Approval card shows ~70 characters on one line; the dangerous part of a long summary is hidden and cannot be expanded
- Where: src/views/views.ts:355-358 (`code.textContent = req?.summary`, `code.title = req?.summary`); src/style.css:643-657 (`.code { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 100% }`); width src/core/layout.ts:46 (`EXPANDED_W = 640`) with `stack(116, 16, …)` leaves ~486 px of text at 12 px mono, i.e. about 65-72 characters. Waiting pill line: views.ts:253 (`${first.tool}: ${first.summary}`, 2-line clamp, style.css:1241).
- What: newlines collapse to spaces and everything after ~70 characters is cut by an ellipsis. The only way to see the rest is the `title` tooltip. No wrap, no scroll, no "Details"; Allow/Deny are offered whatever the length. The server decides what must be shown whole (`SUMMARY_FULL` in gate/approvals.py:59-63: mail_send 8,000, automation 24,000, deferred 24,000, feed_follow 2,000) and the island is a `script` token with `--approvals all`.
  - mail_send (class destructive): `_compose_summary` (connectors/mail_tools.py:576-590) is "Send an email from Gmail (addr)\nTo: …\nCc: …\nBcc: …\nSubject: …\n\nbody". The island's ~70 characters cover the verb, the account and the start of `To:`. Cc, Bcc, subject and body are invisible.
  - Networked script: workspace/tools.py:339-347 gives "Run with network: <first line, 120 chars>"; the island shows ~70 characters of it (18 are the prefix), so a `| sh` or the real host after ~50 characters is cut (the server's web card shows 120).
  - Claude Code: `approvalTarget` (src/claude/session.ts:145-151) gives "Bash · <command>" on the same nowrap line; a multi-line command reads as one line and is cut.
- Impact: a prompt-injected or merely long request is approved on ~70 characters. For mail_send that is the exfiltration path (Bcc, body); for automation/deferred the instructions that will run later are never seen. Only a hover tooltip shows more (see Unconfirmed).
- Fix: let `.code` wrap with a max height and scroll (`white-space: pre-wrap`), and when the summary is longer than what is visible swap Allow for "Open Clara's site" (the card already has that branch for `mayAnswer === false`, views.ts:337-341) or disable Allow until the text was scrolled. At minimum show "… N more characters: review on the site".

### ITS-2 [high] [bug] "Always" on every Clara card sends an answer the server no longer accepts
- Where: src/views/views.ts:362-366 (`always` button); src/source/clara-map.ts:176 (`ANSWERS … always: "allow_always"`); src/source/clara.ts:112-120; Rust twin src-tauri/src/link.rs:44 (`ANSWERS: [&str;4] = allow_once, allow_always, refuse_once, refuse_always`); tests/clara-map.test.mjs:70 asserts it; demo.ts:72.
- What: Clara removed "Allow always" and "Refuse always" (docs/DECISIONS.md:232; `ANSWERS = ("allow_once","refuse_once","allow_conversation")` gate/approvals.py:49; route `answer: Literal[ANSWERS]` api/gate.py:44; tests/test_folder_tools.py:267 expects a refusal of `allow_always`).
- Impact: clicking Always removes the card locally, `decide` rejects, `answered.delete(id); listed.delete(id)`, an error note and sound show, and the next poll (<=3 s) puts the card back with another approval sound. It never grants anything, though the user may think a rule was written.
- Fix: remove the button, the `always` Decision and the `allow_always`/`refuse_always` entries in TS and Rust, and fix the test.

### ITS-3 [medium] [security] The dictation card can be replaced while the microphone stays open
- Where: src/island/island.ts:155-162 (`onNotice` guards `pendingApproval` and the chat, not `State.view === "dictation"` / `dictation.busy`), :258-263 (`onTurnEnd`), :227-241 (`showNote`, ends with `setView(State.defaultView())`), :246-252 (`onApproval`), :444-456 (`collapse`, reached by the `toggleIsland` shortcut, src/island/shortcuts.ts:44-46), src/island/shortcuts.ts:55-58 (`openChat` -> `alert("prompt")`).
- What: the recorder lives in `Dictation`; the card is only a view. Any `alert(view)` or `collapse()` swaps it while `State.dictation.phase === "recording"`, and nothing restores it until the result arrives. Escape needs keyboard focus; only Pause (main.ts) and the shortcut itself stop the recording.
- Impact: a reminder, a Claude Code turn end (likely while dictating), a note or Ctrl+Alt+N hides the timer and Send/Cancel. The microphone stays open with no on-island sign until the 295 s cap, which then auto-sends (src/core/dictation.ts:236-238). Privacy only; the text goes to the tainted dictation conversation.
- Fix: return early in those paths while `this.dictation.busy` (or cancel the dictation first), and restore "dictation" after a note while busy.

### ITS-4 [medium] [bug] `goToAlert` forces the "approval" view on a question card, and a decide on it loses the card
- Where: src/island/shortcuts.ts:60-66 (`host.alert("approval")`) versus `State.defaultView()` (src/core/state.ts, returns "question" for `claude.questions` / `ask`). Consequence: island.ts:696-709 (`approvalKey`), actions.ts:59-72 (`decide`), clara.ts:112-120 (`Number(id)`), clara.ts:76 (`askListed.has -> continue`).
- What: with a Clara `ask` card first, Ctrl+Alt+A shows it with `buildApproval` (question text, Allow/Deny/Always). Y or Allow calls `ClaraSource.decide("ask-<id>")` -> `approvalDecide(Number("ask-…"))` = NaN -> rejects -> note. `State.removeApproval` already removed the card and `askListed` still holds its id, so the poll never re-announces it.
- Impact: Clara's question disappears from the island while she still waits for it. For a Claude Code question, Allow/Deny answers a question card with a bare allow.
- Fix: `alert(State.defaultView())` in that shortcut; make `decide` ignore `req.ask` and not remove non-Claude cards before the send succeeds.

### ITS-5 [medium] [bug] `approvalTarget` shows only 7 field names; MCP/unknown tools are approved by name alone, contradicting its comment
- Where: src/claude/session.ts:128-151 (comment says an unfamiliar tool "still shows whatever identifying string it carries"; `APPROVAL_FIELDS = command, file_path, path, url, query, pattern, prompt`); tests/claude-session.test.mjs:72 asserts `approvalTarget("Mystery", {other:1}) === "Mystery"`.
- What: only the first present known field is shown. `mcp__*` tools, `NotebookEdit` (`notebook_path`), `Skill` show the tool name only. Write/Edit show the path, never the content.
- Impact: Allow on the island authorises an MCP call (a delete, a send) with no argument visible.
- Fix: with no known field, show a capped one-line JSON of `tool_input`; add `notebook_path`; fix the comment or the code.

### ITS-6 [medium] [bug] Question cards have no click guard
- Where: src/views/views.ts:332-358 (approval: `CLICK_GUARD_MS = 600`, `guarded`) versus `buildQuestion` views.ts:454-583 (option buttons call `next()` directly). `putUpCard` (claude/link.ts:70-95) and the sink (main.ts:153-158) call `island.onApproval()` -> `alert(defaultView())`, which switches the view under the pointer.
- What: the approval card ignores clicks for 600 ms so a click meant for the window beneath cannot land on Allow. A single-choice question sends its answer on one click (`next` -> `answerQuestion` -> `claude_answer_question` / `questions_reply`) with no such guard; the Y/N key guard is approval-only too. After question 1 of a multi-question card, a double-click lands on question 2.
- Impact: Claude Code or Clara receives an option the user did not choose and acts on it. The relay validates answers against the asked question (hook/src/reply.rs `answers_fit`), so an answer to the wrong request is dropped, but a wrong option of the right question is not.
- Fix: reuse the guard: record `shownAt` when `requestId` or `index` changes in `buildQuestion.sync` and ignore clicks for 600 ms.

### ITS-7 [low] [bug] Y/N ignore `mayAnswer`; key auto-repeat can approve the next card
- Where: src/island/island.ts:696-709 (`approvalKey`: no `req.mayAnswer` check, no `e.repeat` check); views.ts:346-349 hides the buttons when `mayAnswer === false`; actions.ts:59-72.
- What: for a request this token may not answer the buttons are hidden but Y/N still call `decide`; the server refuses (403), the card is removed locally and returns at the next poll with an error note. A held Y repeats after ~500 ms and the per-card 600 ms guard is reset per card, so holding Y past 0.6 s approves the next card unseen.
- Fix: check `req.mayAnswer !== false` and `if (e.repeat) return`.

### ITS-8 [low] [bug] `State.resetFeed()` on a source switch drops Claude Code's waiting cards
- Where: island.ts:147-152 (`setSource` -> `State.resetFeed()`), state.ts `resetFeed` (`this.approvals = []`), main.ts:173-186 (`connect`: at start-up and when the link goes demo<->Clara, e.g. "Forget it" on the token), claude/link.ts:29 (`cardTimers` not cleared).
- What: Claude Code's approvals do not belong to Clara's source but are wiped with it, with no `claude_decline`. The relay waits its ~2 minutes and Claude Code hangs instead of asking in the terminal at once. A request arriving between `registerClaude` (main.ts:142) and the end of `connect` is lost the same way.
- Fix: keep entries with `.claude` in `resetFeed`.

### ITS-9 [low] [bug] A permission card outlives an answer given in the terminal until the turn ends or 110 s pass
- Where: claude/session.ts:84-85 (`TURN_OVER = Stop, StopFailure, UserPromptSubmit, SessionEnd`), :280-286 (PostToolUse drops cards only for AskUserQuestion), claude/link.ts:23 (`CARD_MS = 110_000`).
- What: a later PreToolUse/PostToolUse of the same session proves the request is over but does not drop the card; the stale card then answers a request nobody waits for (Rust: "no pending request"). See Unconfirmed.
- Fix: drop that session's cards on its next PreToolUse/PostToolUse after the request.

### ITS-10 [low] [duplicate] Settings shape declared twice and already different
- Where: `Settings` + `DEFAULT_SETTINGS` src/core/state.ts:46-90 versus `Settings` + `Default` src-tauri/src/settings.rs:14-61, 84-107.
- Differences: Rust-only `phoneLink`, `phoneDetails`, `phoneAnswers`, `phoneDiffs`, `phoneUsage` (settings.rs:52-58; `save_settings` copies them back from the current state, lib.rs:68-73) are missing from the TS interface and defaults but arrive at run time (`{...State.settings, ...boot.settings}`, main.ts:48) and are sent back on every save. TS-only fields: none. `desktopClara` is optional in TS, owned by Rust. `absenceInterval` is in both (state.ts:51,84; settings.rs:21,91) and read nowhere (grep over src, src-tauri, hook, android: declarations only). The `openOn` default is a third copy (state.ts:96 vs settings.rs `default_open_on`; also `NOTICE_CATEGORIES` and `NoticeCategory`). Other twin tables are tested in step (shortcuts, `sendsTokenInClear`); this one, `ANSWERS` (ITS-2) and `TOKEN_KEY` (src/settings/main.ts:20 and src/settings/server.ts:11, both "link.rs TOKEN_KEY") are not.
- Fix: delete `absenceInterval` from both; add the five phone fields to the TS type as read-only; a test comparing the field lists (like tests/shortcuts.test.mjs); export `TOKEN_KEY` once from settings/ui.ts.

### ITS-11 [low] [bug] Whole-object settings saves can overwrite a newer field from the other window
- Where: settings/ui.ts:19 (`save = () => Bridge.saveSettings(page.settings)`), island saves clara.ts:211 (`remember`), actions.ts:107-125, island/dictation.ts:129; handlers main.ts:132 and settings/main.ts:104; Rust `save_settings` lib.rs:57-80.
- What: each window holds a full copy and writes all of it. If the island changes `conversation` or `dictationNoticeSeen` and the Settings window saves an unrelated switch before hearing `settings-changed`, the old values are written back (the chat continues the previous conversation; the one-time dictation notice reappears). Rare; no versioning.
- Fix: a Rust `patch_settings(partial)` command, or ignore fields the page did not change.

### ITS-12 [low] [duplicate] Two near-identical three-row tickers
- Where: src/views/ticker.ts (`Ticker`, 153 lines) and src/views/steps.ts (`StepTicker`, 212 lines): same `ROW_H`, `DURATION`, `MAX_QUEUE`, `EASE`, `DIM`, `OLDER_SCALE`/`COMPLETED_SCALE`, `rest()`, `sync()`, `tick()`, `place()` maths; only the row content differs.
- Fix: one generic ticker with a `renderRow` callback.

### ITS-13 [low] [perf] Markdown re-parsed and re-rendered whole on every streamed token; chat history re-rendered on every message
- Where: views/chat.ts:106-117 (`onText` -> `renderMarkdown(live, text)` with the whole text), markdown.ts:263-265 (`replaceChildren`), chat.ts:154-162 (`clear(log)` and a render of every message when the count changes); `State.chatHistory` is uncapped (state.ts, pushes at chat.ts:96, 120). The inline regex (markdown.ts:116) has a `\[([^\]\n]+)\]\(` branch that rescans to end of line for each `[`: quadratic on a long line of `[`.
- Impact: O(n^2) work over a long answer on the main thread shared with Mochi's frames.
- Fix: render only the changed last block while streaming; cap the history (Rust already loads only 12, link.rs `chat_history`).

### ITS-14 [low] [perf] An unchanged status still wakes the whole island every 3 s
- Where: state.ts `setStatus` (always `notify()`), clara.ts:68-72, island.ts:136-139 (`State.subscribe` -> `dirty = true; ensureRunning()`), main.ts:147. Also `buildOverview.sync` rebuilds the "Review" button on every sync in the waiting view (views.ts:239-250).
- What: while hidden or compact, each poll runs a rAF frame, `syncDom`, `desktop.sync` (JSON.stringify) and phone scheduling, although the frame loop's comments say nothing may keep it alive while hidden. A click straddling a poll tick on "Review" is swallowed (the code's own comment about pills describes the same problem).
- Fix: compare with the previous status before `notify()`; build the waiting body once.

### ITS-15 [low] [bug] Phone snapshot carries full file paths although its comments and tests say "a file is a name"
- Where: claude/phone-map.ts:5 ("Nothing here is a path … a file is a name"), :97-104 (`files[].name: d.path`), :127 (`name: diff.path`), tests/phone-map.test.mjs:87-91 (titled "listed by file name", asserts `"C:\\p\\a.ts"`).
- Impact: the paired phone gets `C:\Users\<name>\…` for every edit when "The files it changed" is on, against the stated rule (the project is reduced to a folder name). The phone is paired and pinned, so low.
- Fix: send `fileName(d.path)`, or fix the comment and test title.

### ITS-16 [low] [dead] `ALTGR_CHARACTERS` and `absenceInterval`; mislabelled shortcut hint
- Where: src/core/shortcuts.ts:304-315 exported table; only comments name it (shortcuts.ts:11, src-tauri/src/shortcuts.rs:20), no code or test reads it. `absenceInterval`: see ITS-10. `SHORTCUT_TEXT.island.byNumber` says "Go to pill 1 or 2" (shortcuts.ts:31,334) although `pillByNumber` handles three pills.
- Fix: delete or turn into a comment; fix the label.

### ITS-17 [low] [bug] Possible duplicate frame loops in the desktop Mochi window after hide/show
- Where: src/desktop/main.ts:153-178 (`schedule`/`frame`), :103-122 (`setVisible`).
- What: `schedule` sets `this.timer` to a setTimeout id whose callback requests an animation frame and only there nulls `this.timer`. `setVisible(false)` clears the (already fired) timeout and nulls it, but the pending rAF stays (throttled while hidden). After `setVisible(true)` starts a new timeout, the old rAF callback fires, nulls the new id and calls `frame()` -> `schedule()`: two loops run for good.
- Unconfirmed (see below). Effect: double CPU on a small canvas.
- Fix: generation counter, or cancel the rAF in `setVisible(false)`.

### ITS-18 [low] [bug] `Dictation.stopAndSend` not wrapped: a throwing `recorder.stop()` leaves "Transcribing" stuck
- Where: src/island/dictation.ts:200-221 (`await this.finish(mic)` outside the try), :224-242 (`recorder.stop()` inside the Promise executor).
- What: an `InvalidStateError` rejects `stopAndSend` (called as `void`), `dictationSend` is never called and the state stays `transcribing` until Cancel. The microphone is closed by the 2 s guard timer, so no leak.
- Fix: try/catch and `this.fail(run, {kind:"recorder", message})`.

### ITS-19 [low] [security] Hardening notes (no exploit found)
- Markdown links: `safeWebUrl` allows http(s) only and Rust `open_url` re-checks (lib.rs:186), but the clicked text can differ from the target (target only in `title`), and `auxclick` / the context-menu "open link" are not intercepted (markdown.ts:181-184 handles `click` only). Show the host next to the text, or drop links in tainted conversations.
- Pairing QR: `document.importNode(new DOMParser().parseFromString(svg,"image/svg+xml").documentElement, true)` (settings/phone.ts:41) puts live SVG into the DOM; safe today because Rust's `qrcode` makes it (phone_link/mod.rs:201-207) and the CSP blocks inline handlers.
- CSP has no `base-uri` / `form-action` / `object-src` (default-src does not cover base-uri and form-action); harmless without HTML injection, cheap to add.
- `sendsTokenInClear` (core/address.ts) is advisory in the UI; release builds enforce it in Rust (link.rs:165).
- Checked and fine: no innerHTML sink in the slice; `h()` uses setAttribute/textContent; `style` strings only carry internal palette values; `t(key)` with server-supplied keys is a plain table lookup; `open_url` filters http(s) in Rust and uses rundll32 FileProtocolHandler with an argv list; event timestamps are UTC with offset (timeutil.iso) so `Date.parse` is right; `Y`/`N` act only on the "approval" view, never in a text field; Claude cards route on `req.claude` and Clara cards on id, ids cannot collide (numeric / `claude-…` / `ask-…`); a Claude answer for a wrong request is rejected by the relay.

## Unconfirmed

- ITS-1 tooltip: whether WebView2 shows a native `title` tooltip on the island window (click-through logic in Rust, `WS_EX_NOACTIVATE`) and how many characters it shows (Chromium truncates long tooltips). Confirm by hovering a 5,000-character summary in a real run.
- ITS-9: whether Claude Code shows its terminal dialog while the PermissionRequest hook waits (then a terminal answer leaves the card up). Confirm with a hand-made hook event.
- ITS-17: whether WebView2 pauses `requestAnimationFrame` for a hidden Tauri window. Confirm by counting `frame()` calls after several fly-out/fly-home cycles.
- Markdown link middle-click / "Open link in new window": default context menu on or off in release and `NewWindowRequested` handling in wry/Tauri. Remote origins get no IPC without a `remote` capability, so impact is low either way.
- Y/N with the island unfocused: the island takes the keyboard only for chat, `toggleIsland`/`goToAlert` and the question line; not run.
- `originOf` maps every situation that is not discord/unattended to "Chat"; only matters if the server adds a mode (gate/actions.py:247 lists two).

## Not covered

- src/mochi/* and public/sounds (third-party, per the brief); src/style.css (1602 lines) and src/settings/settings.css only grepped for the approval-card rules; src/i18n/strings.json not checked entry by entry (scripts/i18n-keys.mjs does it).
- scripts/test-clara/* (PowerShell, fake_ollama.py, shims) and tests/fixtures only skimmed; tests/palette.test.mjs and tests/address.test.mjs not read.
- Rust, Kotlin and the relay were read only to confirm a TS finding (link.rs `ANSWERS`, `sends_token_in_clear`, `chat_history`; lib.rs `save_settings`, `open_url`; platform.rs `open_url`; claude_code.rs `claude_answer_question`; hook reply.rs; phone_link `qr_svg`; tauri.conf.json; capabilities/default.json). They belong to other reviewers.
- Server files read to verify: gate/approvals.py (`ANSWERS`, `SUMMARY_FULL`), api/gate.py (`Decision`), connectors/mail_tools.py (`_compose_summary`), workspace/tools.py (`_describe_run`), timeutil.py (`iso`).
- Nothing was executed (read only); the node tests were not run.
