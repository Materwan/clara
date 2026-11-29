# Agent loop, models, memory, skills

Part: Clara server. Map of this slice: [codebase-map.md](../codebase-map.md).

## Findings

### AGT-1 [medium] [bug] A stopped turn records the calls that already ran as "[not run: the answer was interrupted]"
- Where: agent/turn.py:894 (assistant row with `tool_calls` stored before the tools run), 905-918 (tool rows added only after `_run_tools` has finished for the whole round), 958-972 and 1458-1483 (`_keep_interrupted`: `answered = sum(1 for row in rows[last + 1 :] if row.role == "tool")`, every call after that gets `NOT_RUN`).
- What: `_run_tools` fills the local dict `results` call by call (turn.py:1158, 1196, 1259), but `rows` gets the tool rows only in the loop at 914-918. If the turn is cancelled, fails, or the server stops during a later call of the same round (an approval wait, a second sequential batch), `_keep_interrupted` has no tool rows, so it writes `[not run: the answer was interrupted]` for every call of the round, including those that completed and acted. `results` is not passed to it.
- Impact: the stored conversation tells the model that a finished action did not happen (a file written, a fact saved, a mail sent after an approval already marked `told=True`). The next turn can redo it, and the person gets a second card or a duplicate. The header of turn.py promises "so Clara knows what changed".
- Fix: pass `results`/`ids` to `_keep_interrupted` and, for the leading run of calls that have a result, add `TurnRow("tool", results[id], tool_name=...)` in call order before the `NOT_RUN` rows (the leading-run order matters because `OpenAIBackend.convert` pairs results to calls by position).

### AGT-2 [medium] [security] The global memory lacks every guard of the scoped memory: a tainted turn can hide or delete a confirmed fact, and can fill the memory with unconfirmed ones
- Where: tools/memory_tools.py:63 (`if where and context.turn.tainted and replaces not in (None, "")` — only for a project/automation scope), 125-146 (`_forget`: the tainted refusal is `if fact.scope and context.turn.tainted`), memory/facts.py:175 (`if scope and replaces is not None and not confirmed`), 179-180 (`if scope: self._check_room(...)`), deploy/default-mode.toml (class `memory` = approve, no `tainted` line).
- What: after reading a hostile mail or page, `remember(fact="...", replaces=<id of a confirmed global fact>)` stores a `tool` (unconfirmed) fact and sets `superseded_by` on the confirmed one; `facts.live()` then shows only the unconfirmed replacement. `forget(<id>)` deletes a confirmed global fact and writes a tombstone, so Clara cannot save it again by herself (`facts.py:167`). Neither call asks (default mode approves class `memory`, also when tainted). `_check_room` (100 live facts, 20 waiting) runs only `if scope:`, so the global memory takes any number of `tool` facts; `live()` orders "pinned first, then newest first" and `_facts` fills `facts_token_budget` (2,000 tokens) in that order, so a flood pushes older unpinned confirmed facts out of the prompt.
- Impact: fact ids are printed in the prompt (`- [12] ...`), so injected text can name them. Confirmed personal facts (rules such as "never send X to Y") can be replaced by attacker text or deleted until the owner re-adds them. The docs only say a tainted turn "can still write junk ... facts (unconfirmed when tainted)", and explicitly forbid replace and delete for scoped memory.
- Fix: apply the scoped rules to the global scope: refuse `replaces` and `forget` of a confirmed fact when `context.turn.tainted`, and run `_check_room(waiting=...)` for the global scope (or give class `memory` a `tainted = "ask"` line for `remember`/`forget`).

### AGT-3 [medium] [security] With `CLARA_PURGE_SUMMARISED=true`, compaction deletes the tool rows that carry the conversation's taint
- Where: memory/conversations.py:451-455 (`DELETE FROM messages WHERE conversation_id = ? AND id <= ?`), 501-507 (`tool_names`: "in any of its turns (summarised ones too)" — only true while the rows exist), agent/turn.py:554-560 (`_read_untrusted` = `conversations.is_tainted(...)` or a taint tool among `tool_names`), 1677-1678 (purge after summarising).
- What: for tools with `taints=True` (web, mail, Drive, GitHub, folder, `delegate`) the taint is persisted only by the names of their stored tool rows. `conversation_taint` is written only by `ToolContext.taint()` and `delegate`. `_compact_locked` never records a taint before purging. After a compaction with purge on, `tool_names` no longer lists the taint tools: `starts_tainted` is False and `build_messages` no longer sets `state.tainted`, although the summary and the replies carry what was read.
- Impact: read a hostile mail, let the conversation compact (automatic at 80% / 40k tokens), and the next turn runs with the normal verdicts instead of the `(if tainted)` ones (mail send, fetch of unknown addresses, facts stored as `model` not `tool`). Default is `purge_summarised = False` (settings.py:99), so this needs the opt-in setting.
- Fix: before `purge_summarised`, call `self.s.conversations.taint(conversation_id, "summarised")` when any row about to be deleted is a tool row of a `taints` tool (or whenever `_read_untrusted` is already true).

### AGT-4 [medium] [bug] A cut or aborted model stream is stored as a complete answer, and broken tool-call JSON becomes `{}` and still runs (still present from 2026-10-21 openai.py:79 and openai.py:241)
- Where: llm/openai.py:77-85 (`_arguments`: `except ValueError: ... return {}`), 248-258 (a malformed chunk is skipped), 297-311 (after the loop the calls are emitted whatever ended the stream); llm/ollama.py:104-129 (no check for `done`, `done_reason`). `grep finish_reason|done_reason|stop_reason src/clara/llm` finds nothing.
- What: the OpenAI backend ends the stream at `[DONE]` or at EOF without telling the difference, and never reads `finish_reason` (`length`, `content_filter`). A proxy that closes the connection, or an output limit, leaves partial text (kept as the answer) or partial tool arguments, which `_arguments` turns into `{}`; `Toolbox.call` then runs the tool with no arguments (any tool whose parameters are all optional does something other than what was asked). Ollama likewise accepts a stream that never sent `done: true`.
- Impact: silently truncated answers stored as complete; a tool call with lost arguments executed.
- Fix: remember `finish_reason`/`done`; if the stream ended without it raise `LlmError`, and on `length` add a visible note to the answer. Make `_arguments` raise (so the turn returns "arguments were not valid JSON" as the tool result) instead of returning `{}`.

### AGT-5 [medium] [bug] The post-answer compaction runs outside the conversation lock, and the prompt is built from a conversation row read before the lock (still present from 2026-10-21 turn.py:593)
- Where: agent/turn.py:799 (`async with lock as discarded:` ends at 1008), 1028-1035 (`if compact: ... await self._compact_locked(conversation.id, choice=choice)` — same indentation as the `done` yield, after the lock is released), 378-456 (`plan()` reads the conversation), 653 (`summary=conversation.summary`) and 660-662 (`history(..., conversation.summary_upto, ...)`) both use `plan.conversation`, refreshed only when this very turn compacted (841).
- What: `_compact_locked` is named for, and `Agent.compact` and `_fit` run it under, the conversation lock; the automatic one after `done` is not. A next question queued behind the lock starts while that summary is still being written; its `plan` was read before, so it prompts with the old summary and the old `summary_upto`. Two summarisations can also run at once and the later `set_summary` wins, which can move `summary_upto` back.
- Impact: with the default settings: wasted tokens and duplicated content in one prompt. With `CLARA_PURGE_SUMMARISED=true`: rows already summarised and deleted are in neither the stale summary nor the history, so that turn loses context; a regressed `summary_upto` after a purge loses rows for good.
- Fix: take `self._lock(conversation.id)` around the compaction at 1031, and re-read the conversation after acquiring the lock in `_turn` (`plan = replace(plan, conversation=self.s.conversations.get(...))` right after line 799).

### AGT-6 [low] [security] `search_history` hands text of tainted conversations to a clean turn without tainting it
- Where: tools/memory_tools.py:155-164 (`_search_history`, no `taints`, class `memory` read = approve), memory/conversations.py:794-806 (`search`: only `c.incognito = 0`; FTS indexes every `user` and `assistant` row, trigger in db/migrations/0001_initial.sql).
- What: assistant replies that repeated a hostile page, and the first message of an automation run (written to carry the event's text, see agent/turn.py `trusted_text` comment and automations/message.py), are returned as 24-token excerpts into a conversation that read nothing outside.
- Impact: a short injection planted in an earlier tainted conversation or event reaches a clean turn labelled "(data, not instructions)" and is not tainted; the gate then applies the untainted verdicts.
- Fix: skip rows of conversations that are tainted (`conversation_taint` or a taint tool among their tool rows) and of `kind = 'schedule'`, or mark `search_history` `taints=True`.

### AGT-7 [low] [security] The approval follow-up message makes outside text count as "addresses the person wrote"
- Where: agent/turn.py:1728-1743 (`followup()`: `ChatRequest(message=message, client="server", mode="unattended", ...)`, no `trusted_text`), 771-773 (`written = request.message` → `state.trusted_urls |= urls_in(written)`, `state.private.allow(written)`), 779-787 (later turns: user rows of client `server` are skipped only when `of_a_run`), gate/approvals.py:157-161 and 526-529 (the follow-up text contains `Result: {self.result[:300]}` of the approved action).
- What: the 300 first characters of an approved tool's result (a script's output, a Drive read, a fetch report) are stored as a user message of the conversation; its URLs become trusted for `web_fetch` (read without asking) in that turn and, through the history scan, in the next 30 turns of the conversation, and its text is excluded from the private-text search check (`egress.PrivateText.allow`).
- Impact: an attacker-controlled address inside an approved result can be fetched with a GET and no card; the search-query screen is blind to that text. Small (300 characters, a report header uses much of it), but it breaks the "only addresses you wrote" rule.
- Fix: give the follow-up `trusted_text=""` and skip `client == "server"` user rows in the history scan (turn.py:782) for every conversation, not only runs.

### AGT-8 [low] [security] Provider error text (can echo the prompt) is logged at WARNING/INFO and shown, against the "never its text" rule
- Where: agent/turn.py:839, 1034, 1525, 1287, 1714 and agent/goals.py:481 (`log.warning("... failed: %s", ..., error)` with `error` an `LlmError`); llm/openai.py:260-266 (a mid-stream `error` message is put into `LlmError` whole, not cut to 300 characters like `_error_detail`), llm/ollama.py:112 (`raise LlmError(f"{self.label}: {part['error']}")`, uncut); turn.py:956 (`reason = str(error)` stored in the conversation).
- What: docs/DATA-MAP.md line 14-16 and agent/model.py:11-13 say the text of a failed model call goes only to the debug log while `/debug on`; the live log (INFO and up, Admin Logs tab, journal) has no such text. These log lines carry `str(LlmError)`, up to 300 characters of the provider's body (uncut for a mid-stream error). Providers such as Mistral (validation errors with `input`) and some 400s quote the offending input.
- Impact: prompt fragments (the compaction transcript, a title excerpt) end up in always-on logs and in the Admin page.
- Fix: log `type(error).__name__` and `status_of(error)` as agent/reader.py does; cut the mid-stream message at openai.py:263 and ollama.py:112.

### AGT-9 [low] [security] Results of client-side tools are never tainted and never counted as private
- Where: agent/turn.py:1125 (`remote = [... if call.name in client_tools]`, no `Toolbox.call`), 1215 (`results.update(await self._wait_for_client(...))`), 554-560 (`_read_untrusted` looks only at `toolbox.get(name).taints`, a client tool is not in the toolbox); tools/base.py:351 and 446 (`private.add` only on server tools).
- What: `clara-chat --local-tools` (`local_read` of files in the folder you started in) returns text that goes to the model with no taint and no `PrivateText` entry, in this turn and in later turns of the conversation. Results are not clipped (`api/chat.py:306`: 60 MB each). docs/DECISIONS.md:192 keeps that client unchanged, and THREAT-MODEL.md does not list it (only the web folder tools).
- Impact: a hostile file in a cloned folder can steer a turn that then runs with the untainted verdicts; the egress screen does not know the file's text.
- Fix: set `state.tainted = True` and `state.private.add(text)` for each client result at line 1215 (one line), and say so in THREAT-MODEL.md.

### AGT-10 [low] [security] The quarantined reader's model is chosen from the conversation's model, not the model of the turn
- Where: agent/reader.py:379-391 (`_choice` uses `conversation.model` and `conversation.local_only`), callers pass only `conversation_id` and `local_only` (connectors/tools.py:129, connectors/mail_tools.py:260/330/417, workspace/tools.py:111); api/chat.py:146 (`model=body.model`, "for this turn only"), agent/turn.py:400.
- What: a turn that overrides the model with a local one while the conversation's model is hosted (or the default is hosted) gets a hosted reader (`reader_model` or `upkeep_model`). Router.reader's rule "local when the conversation is answered by a local model" does not see the override.
- Impact: raw mail/page text goes to a hosted provider although the person chose a local model for that message.
- Fix: put `choice.local` in `TurnState` and pass `local_only or state.local_model` to `Reader`.

### AGT-11 [low] [bug] The skill name regex accepts a trailing newline
- Where: skills/parse.py:44 (`NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")`), 299 (`NAME.match(parsed.name)`).
- What: `$` matches before a final "\n" (checked: `NAME.match("abc\n")` is truthy). A quoted frontmatter value `name: "abc\n"` is parsed with a real newline (`ESCAPES`, parse.py:148) and passes. The stored name can then never be run or removed by typing it (`skill_run` strips the name; `COMMAND` stops at whitespace); `prompt_block` flattens whitespace, so the prompt itself stays one line per skill.
- Impact: an unusable and hard-to-delete skill row; no injection found.
- Fix: `fullmatch` (or `\Z`) in `read_skill_md`.

### AGT-12 [low] [bug] Two synchronous routes complete asyncio futures from a worker thread
- Where: api/chat.py:295-306 (`def tool_results` → `Agent.submit_results` → `pending.future.set_result`, agent/turn.py:339), api/forms.py:128-142 (`def reply_to_questions` → `questions.reply`, connectors/asks.py:199-201).
- What: FastAPI runs `def` routes in a thread pool; `Future.set_result` schedules its callbacks with `loop.call_soon`, which is not thread-safe (RuntimeError under asyncio debug mode, no loop wake-up by itself). It works today because the worker's completion wakes the loop right after.
- Impact: latent: a debug run (`-X dev`) fails; any change to how the route returns could add a delay of up to the 15 s keep-alive tick.
- Fix: make both routes `async def` (they do nothing blocking).

### AGT-13 [low] [security] `TextCalls` turns LongCat markup found in any provider's text into a tool call
- Where: llm/openai.py:239 (`written = TextCalls(tools) if tools else None`, for every OpenAI-compatible provider: Gemini, DeepSeek, Mistral, OpenCode), 286, 299-311; llm/textcalls.py:36-75.
- What: the parser is not limited to LongCat. If a model quotes untrusted text that contains `<longcat_tool_call>name <longcat_arg_key>k</longcat_arg_key>...`, the markup is hidden from the displayed text and becomes a real call (only for names in the offered schemas; the gate still decides). If the same stream also has real `tool_calls`, `found` is dropped (`elif found`) and the hidden markup is lost.
- Impact: a page or mail can get a call attempted that the model never meant, and the person sees neither the markup nor why. Gated, so low.
- Fix: enable `TextCalls` only for the flavours that need it (a flag on `OpenAIFlavor`), and keep the markup visible when the call is discarded.

### AGT-14 [low] [bug] An expired fact blocks saving the same fact again (still present from 2026-10-21 facts.py:109)
- Where: memory/facts.py:169-173 (`SELECT * FROM facts WHERE scope = ? AND text_key = ? AND superseded_by IS NULL`, expiry not tested) with the unique index `facts_live_key (scope, text_key) WHERE superseded_by IS NULL` (db/migrations/0023_scoped_facts.sql:8); tools/memory_tools.py:88-89 answers "Already known".
- What/Impact: "in Lyon until Friday" expires, the person says it again next month, Clara answers "Already known (id N)" and nothing is shown to her.
- Fix: when `existing` is expired, update its `expires_at` (or supersede it) instead of returning it.

### AGT-15 [low] [bug] The summariser sees clipped, unescaped lines, while purge can delete the originals (still present from 2026-10-21 compaction.py:54)
- Where: agent/compaction.py:17-20 (`MESSAGE_CHARS = 1_500`, `TOOL_RESULT_CHARS = 300`, `TOOL_ARGUMENT_CHARS = 200`), 41-62 (`_clip`, `message_line`), 74-75 (`build_transcript` joins lines with "\n").
- What: a long user instruction or a long assistant answer is summarised from its first 1,500 characters; with `CLARA_PURGE_SUMMARISED` the rest is deleted, against the module's "Nothing is dropped silently". A tool result or assistant text that contains a newline followed by `Person: ...` forges a line the summariser reads as the person's words (no escaping of the role prefix); the summary then enters the system prompt (`prompt.py:121`).
- Impact: lost detail in long instructions; a crafted page can plant a "Person:" line in the summary. The conversation stays tainted (except under AGT-3), so the gate's raises still apply.
- Fix: indent continuation lines of each message in `message_line` (or collapse newlines), and clip at the head and the tail.

### AGT-16 [low] [perf] `Catalog.listing`/`shown`/`info` do 3 point queries per model, on the event loop
- Where: llm/catalog.py:177-194 (`info` → `_is_shown` → `_row`, `_window` → `capabilities` → `_row`, plus `row = self._row(ref)`), 196-209 (`listing` calls `info` for every listed model), 211-227; `refresh` also upserts one row per model per refresh (126).
- What: for a provider that lists hundreds of models (Ollama cloud, OpenCode) a single `GET` of the model list runs ~3 SELECTs per model and one UPSERT per model each minute.
- Impact: tens of milliseconds of blocked loop per call; small.
- Fix: read `SELECT * FROM models` once per call and pass the row dict, and batch the upserts in one transaction.

### AGT-17 [low] [bug] Some loops have no bound: side-job model calls, calls per round, tool time
- Where: agent/model.py:280-292 (`complete()` passes `budget=None`: titles, summaries, judge, reader have only the first-token (300 s) and idle (120 s) limits, so a model that trickles a chunk every 100 s never ends and holds a background slot and the compaction); agent/turn.py:1129-1140 (no cap on calls per round: all consecutive `parallel` tools of one reply are gathered; 35 tools are parallel, among them web fetch/search, mail read, delegate); tools/base.py:437-452 (`Toolbox.run` has no outer deadline: a tool without its own timeout holds the turn, and the 15-minute `answer_budget` counts model time only).
- Impact: a hung provider or tool holds a conversation lock, a slot or an unattended run until the server restarts.
- Fix: `asyncio.timeout` around `complete()` (the budget class already exists), a cap on calls per round (for example 16), and a per-tool deadline in `Toolbox.run`.

### AGT-18 [low] [bug] `with_idle_timeout` mislabels a mid-stream stall when the first and idle waits are equal
- Where: agent/model.py:89 (`if wait == first:`), 162-165 (`first, idle = min(first, budget.left), min(idle, budget.left)`).
- What: when the budget left is below both timeouts, `first == idle`, so a stall after the first chunk raises `ModelSilent` ("took more than X seconds to start answering") instead of `ModelTimeout`. `started` still decides the hand-over, so only the message and the 504 text are wrong. Also, a stream whose first chunks are only token counts keeps `started` False but switches `wait` to `idle`.
- Fix: use a flag (`first_chunk_seen`) instead of comparing the values.

### AGT-19 [low] [bug] Retired provider backends are only closed at shutdown (still present from 2026-10-21 providers.py:296)
- Where: llm/providers.py:269-272 (`forget_backends` appends to `_retired`), 303-310 (`aclose`).
- What/Impact: every key or enable/disable change leaves one `httpx.AsyncClient` per backend open until exit. Also `forget_backends` is called from sync routes (api/models.py:55, console) while the loop iterates `_backends` in `backend()`; a dict changed during iteration error is possible but rare.
- Fix: close retired backends after the last stream using them (or on a timer), and guard the dict with the loop thread.

### AGT-20 [low] [duplicate] Parallel helpers and constants
- Truncation: `_shorten` (agent/turn.py:162), `_short` (agent/goals.py:390, identical body), `_cut` (agent/reader.py:264, with `rstrip`), `_cut` (skills/store.py:85, with whitespace folding), `_clip` (agent/compaction.py:41), plus `one_line` (gate/outside.py:29).
- Round logic copied between `_turn` and `_aside`: the `call_dicts` construction with `extra_content` (agent/turn.py:885-889 and 1419-1423), the assistant message with `thinking` (890-893 and 1424-1427), the tool rows loop (914-918 and 1438-1441).
- `CHARS_PER_TOKEN` is defined as 3.5 in agent/estimate.py:7 and as 2.5 in agent/reader.py:37 under the same name (deliberate, but they can drift; `compaction.transcript_budget` uses the first).
- `READ_TIMEOUT = 600.0` in llm/ollama.py:15 and llm/openai.py:26; `_error_text` (llm/ollama.py:24) and `_error_detail` (llm/openai.py:98) do the same job with different edge cases (this is how the mid-stream error got no cut, AGT-8).
- Fix: one `shorten` helper in a small module, one function that builds the assistant/tool rows of a round.

### AGT-21 [low] [dead] Unused code
- `WEB_TOOLS` (agent/turn.py:112): no reference in src or tests.
- `Run.followers` (agent/runs.py:77-79): used only by tests.
- `LlmError.retry_after` (llm/types.py:45-49, set at llm/openai.py:161-164): read only by tests/test_providers.py:296; no code retries or waits on it (and a transient 429/503 on the only model fails the turn at once, there is no same-model retry).
- Fix: delete, or use `retry_after` for one retry of the first model.

## Unconfirmed

- Gemini's OpenAI-compatible stream may send several tool calls with the same `index` (0): llm/openai.py:289-294 would then concatenate their names and arguments into one call. Confirm with a recorded Gemini stream with two parallel calls (tests/test_providers.py does not cover it).
- Does an unattended automation/reminder run have an overall deadline? No `wait_for`/`asyncio.timeout` appears in automations/ or agent/ around `Agent.answer`; only the model timeouts and tool-level limits (web.py:369 has a deadline) apply. Confirm by hanging a tool in an automation run (see AGT-17).
- `Toolbox.call` catches only `ToolError, ValueError, TypeError` around `prepare`/`describe` (tools/base.py:266) while `Toolbox.run` catches `Exception`; an exception of another type from a `describe` would end the turn through `asyncio.gather` (turn.py:1133, 1143) instead of being text for the model. I found no `describe` that raises one; confirm by calling every tool with `{}` and with wrong types.
- `estimate_tokens` (3.5 chars per token) is calibrated for Latin text; for CJK, emoji or base64/JSON-heavy tool output the real count is higher, `_fit` uses only the estimate (turn.py:1512) and Ollama truncates silently past `num_ctx`. Confirm with a Japanese prompt of about 0.9 of the window on a local model.
- URLs inside attached `<document>` blocks are part of `request.message`, so they count as addresses the person wrote (turn.py:771-773) when `trusted_text` is None (web chat). May be intended (the person attached it); not checked against DECISIONS.
- `Conversations.purge_summarised` sets `parent_id = NULL` on the kept rows (FK `ON DELETE SET NULL`); old inactive versions whose parent was purged then look like siblings of the first kept question in `versions_of`. Confirm on a conversation with a re-asked question before the summary point.

## Not covered

- tools/base.py, gate/ and approvals were read only where the agent loop depends on them (taint, `Toolbox.call/run/execute`, `Approvals` follow-up); their own defects belong to the gate/tools slice.
- Individual tool implementations (connectors, workspace, vault, packs) and the API routes (`api/chat.py`, `api/skills.py`, `api/forms.py` read only around the cited lines).
- knowledge/ingest.py (`read_capped`, `clean_path`) used by skills/parse.py: read as a caller only.
- llm/opencode_models.py contents (generated data), the Svelte/Discord clients, and the Rust/Kotlin apps.
- No code was run and no test was executed (read-only audit); the NAME regex behaviour was checked with a one-line Python expression.
