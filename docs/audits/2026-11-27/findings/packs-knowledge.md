# Tool packs and knowledge

Part: Clara server. Map of this slice: [codebase-map.md](../codebase-map.md).

## Findings

### PAK-1 [high] [security] `read_created_file` diff mode bypasses the workspace quarantine marks, the vault's hidden-folder rule and pathspec literalness
- Where: `packs/tools.py:173-176` (the mark check), `packs/files.py:285-312` (`_read_workspace`, diff branch lines 293-309), `packs/files.py:314-330` (`_read_vault`, `except Exception: note = path` at 319-321, `vault.git.diff(note, ...)` at 324), `knowledge/vault/git.py:390-402` (`diff`), `workspace/store.py:95-99` (`_argv`: no `--literal-pathspecs`; no occurrence of `literal-pathspecs` anywhere in `src/`).
- What: the guard only compares the exact string `ref[3:]` with `marks.untrusted()` (`packs/tools.py:174`). In diff mode the path goes to `git log -p -- <path>` as a pathspec. Git treats `*`, `dir` (a folder) and `:(glob)**` as patterns, so `ws:*`, `ws:mail` or `ws::(glob)**/*` return the day's diffs of every matching file, marked or not, and none is taint-marked or sent through the quarantined reader. Reproduced in a scratch repo: `git log -p -- '*'` printed the diff lines of `mail/attach.txt`, `a.md` and `.obsidian/plugins/x/data.json`. On the vault side `Vault.find()`/`clean()` rejects `.obsidian/...`, `_templates/...`, `.trash/...`, but `_read_vault` swallows that error and passes the raw `path` to `git diff`, so `vault:.obsidian/plugins/x/data.json` (diff mode, any date) returns plugin settings (API keys) that were ever committed.
- Impact: `ws_read` forces text that came from outside (a saved mail attachment, a networked script's output) through the quarantined reader and taints the turn (`workspace/tools.py:99-130`); `read_created_file(ref="ws:mail", mode="diff", date=...)` hands the raw text to the conversation untainted, the exact thing the marks exist to prevent. It is one argument value, and the daily-note automation already calls this tool in diff mode.
- Fix: run git with `--literal-pathspecs` (add it to `Workspace._argv` and `GitSync.git`); in `_read_workspace` diff mode refuse unless the cleaned path is an existing regular file in the workspace and run the marks check on the cleaned path (and on any marked file under a folder, using `Provenance`'s folder helpers); in `_read_vault` drop the `except Exception: note = path` fallback for paths `Vault.clean` rejects (keep it only for a path that is a plain note path).

### PAK-2 [high] [security] `vault_edit` skips the secret scan that the other vault writers run
- Where: `knowledge/vault/tools.py:241-256` (`vault_edit` uses `fixed("vault_write", "write", ...)`, which builds `Action` with no `secret_kinds`); compare `:81` (`vault_write`), `:138` (`vault_daily`), `:157` (`vault_daily_block`), which pass `secret_kinds(...)`. `gate/actions.py:170` puts `vault_write` in `OUTSIDE`; `gate/engine.py:94-96` raises to ask only `if action.secret_kinds and action.klass in OUTSIDE`.
- What: `new_text` and `append` are never scanned. The vault is pushed to a git remote (`LEAVES_MACHINE` reasons for the class), and `docs/DECISIONS.md` line 224 says the secret check "raises to ask in every mode and nothing suspends" it.
- Impact: in the default mode a clean-turn `vault_edit` approves, so an API key or token that Clara read from a file or a mail is appended to a note and pushed to the remote with no card, while the same text through `vault_write` would ask.
- Fix: give `vault_edit` a describe function like `_describe_block` that scans `new_text` and `append` (`tuple(secret_kinds(new_text + "\n" + append))`).

### PAK-3 [medium] [security] The vault follows symlinks in four places outside `Vault.clean()`
- Where: `knowledge/vault/vault.py:356-362` (`_daily_template`: `template.is_file()` / `read_text` on `_templates/daily.md`, written into every new daily note at 416 and 533, then committed and pushed); `packs/files.py:185-188` (`_vault`: `file.is_file()`, `file.stat()`, `file.read_text`; still present from 2026-10-21 `packs/files.py:171`); `knowledge/vault/vault.py:521-536` (`daily`: `path = self.daily_path(today)` at 523 runs the symlink check BEFORE `git.pull` at 526/531, and the file is read or written after the pull); `vault.py:221` is fine (`find` after the pull).
- What: the module promises "links are never followed" (`vault.py:5`), and `clean()` and `notes()` enforce it, but these paths read through a link that a `git pull` can bring in. For the template case no note path is involved at all.
- Impact: anyone who can push to the vault's remote (a compromised GitHub account or synced device) commits `_templates/daily.md` as a symlink to a file the service user can read (for example the credential file or `/etc/clara/clara.env`). The next daily note (the 23:59 recap makes one every day) copies that file's text into the note, which Clara commits and pushes back to the same remote. Same primitive for `daily` read.
- Fix: one helper `Vault._regular(path)` (not a symlink at any component, `is_file`) used by `_daily_template`, `FilesReader._vault` and `daily`; call `daily_path` after the pull in `daily`.

### PAK-4 [medium] [perf] [bug] `LINK` regex is quadratic and runs on the event loop on model text (still present from 2026-10-21 `vault.py:36`)
- Where: `knowledge/vault/vault.py:37` (`LINK`), used by `clean_links` (368-383, called from `write_block` at 415 inside `async with self._lock`) and by `move` over every note (555-566).
- What: `\[\[([^\]|#]+)...` runs to the end of the text from every `[[` that has no `]` after it. Measured: `"[[a"*5000` (15,000 chars) 2.9 s, `"[[a"*30000` (90,000 chars) 95 s; `MAX_NOTE` is 400,000 characters.
- Impact: one `vault_daily_block` call (or a note with a long run of unclosed `[[`) freezes the whole server for minutes; the vault lock is held meanwhile.
- Fix: bound the class (`[^\]|#\n]{1,200}`) so a link cannot span lines or exceed 200 characters; cap the text length given to `clean_links`.

### PAK-5 [medium] [perf] Search re-indexes the whole vault under the global DB lock; FTS deletes by `path` scan the whole index (still present from 2026-10-21 `vault.py:149`)
- Where: `knowledge/vault/vault.py:163-195` (`reindex_sync`: the walk `for path in self.notes()` at 172 and the file reads at 181 sit inside `with self.db.transaction()` at 167), `:202-204` (`search` pulls and re-indexes on every call), `:183` and `:192` (`DELETE FROM vault_fts WHERE path = ?`), `knowledge/vault/__init__.py:34` (`reindex_sync()` at start), `db/migrations/0001_initial.sql:419-421` (`path UNINDEXED`).
- What: `Database.transaction()` holds the DB RLock for the whole walk, so every event-loop DB call waits (a 10,000-note walk with one `lstat` each took 0.12 s, plus reads of changed notes). Worse, `path` is an UNINDEXED FTS5 column, so each `DELETE ... WHERE path = ?` is `SCAN vault_fts VIRTUAL TABLE` (confirmed with `EXPLAIN QUERY PLAN`). Measured in memory: delete+insert of 2,000 notes 1.4 s, 5,000 notes 9.4 s (quadratic). The first start (empty `vault_notes`) deletes a path that cannot exist for every note, and a `git pull` that changes many notes repeats the scans.
- Impact: start-up of a 5,000-note vault stalls ~9 s with the DB locked; each `vault_search` blocks the loop's DB access for the walk.
- Fix: skip the `DELETE` when `path not in known`; key the FTS row by `rowid` (store it in `vault_notes` and `DELETE ... WHERE rowid = ?`); do the walk and `stat` outside the transaction and take it only to write the changed rows.

### PAK-6 [medium] [perf] Full vault walks and whole-vault reads run on the event loop
- Where: `knowledge/vault/vault.py:577-586` (`prompt_block` -> `notes()`, called at every turn of a conversation with the vault open: `agent/turn.py:626-627`, and again at 937-949), `:131-141` (`find` falls back to `notes()` when the exact path is missing, sync inside `async read`), `:543-575` (`move` reads and rewrites every note, sync, inside the vault lock), `:366` (`index()`), `:405-415` (`write_block` -> `clean_links` -> `index()`), `packs/tools.py:193-220` (`_daily_notes` reads up to 31 files synchronously).
- What: measured on a synthetic 10,000-note vault: `notes()` 0.12 s, `index()` 0.17 s, reading every note 0.26 s, all of it synchronous in coroutines. `Toolbox.run` also calls plain `def` tools (`_list` in `vault/tools.py:69`) directly on the loop.
- Impact: every turn with the second brain open and every by-name `vault_read` costs a 0.1-0.2 s loop stall; `vault_move` stalls longer and grows with the vault.
- Fix: wrap `notes()`/`index()`/`move`'s loop in `asyncio.to_thread`; cache `notes()` per `(root mtime, last pull)` for `prompt_block` (it only needs counts and top folders).

### PAK-7 [medium] [security] [perf] Model-supplied regex in `search_project` runs on the event loop with no limit (still present from 2026-10-21 `projects.py:157`)
- Where: `knowledge/projects.py:166-173` (`search_pattern`: `re.compile(query)` when `regex`), `:176-184` (`matching_lines`), `:610-640` (`search`: loads every file's content, then `pattern.search` per line, and keeps scanning to count files at 633); `tools/knowledge_tools.py:75-76` (plain sync tool, run directly by `Toolbox.run`).
- What: measured `(a+)+$` against `"a"*28+"b"`: 27 s (exponential). A project may hold 20 M characters, and the tool is class `read`, approved in the default mode.
- Impact: one bad pattern (a model slip or an injected instruction) hangs the whole server; the DB lock is not held after the fetch, but the loop is.
- Fix: run `search` in a thread with a deadline (the stdlib `re` cannot be interrupted, so use a process or `google-re2`, already a dependency: `pyproject.toml:21`, `automations/matching.py:22`), or refuse `regex=True` patterns that contain nested quantifiers.

### PAK-8 [medium] [bug] `OverflowError` from `whole_number` escapes `describe` and crashes the turn
- Where: `tools/base.py:458-462` (`whole_number` catches only `TypeError, ValueError`), `tools/base.py:262-267` (`Toolbox.call` catches `(ToolError, ValueError, TypeError)` around `prepare`/`describe`); reached from `packs/automations.py:72-73` (`_number`, used by `_describe_delete` at 331 and `_changes` at 313), `:108`, `:130` (`NUMBERS`), `:135-139`.
- What: `json.loads('{"id": 1e400}')` gives `inf`, and `int(inf)` raises `OverflowError` (reproduced by calling `_describe_delete(None, {"id": inf})`: `OverflowError cannot convert float infinity to integer`). Providers parse arguments with plain `json.loads` (`llm/types.py:75`, `llm/openai.py:81`), which accepts `1e400` and `Infinity`. Inside the tool function the generic `except Exception` in `Toolbox.run` catches it; inside `describe` nothing does, so it propagates through `asyncio.gather` in `agent/turn.py:1134-1138`.
- Impact: a model that writes `"id": 1e999` (or an injected instruction asking for it) ends the turn with an error instead of a tool error the model can read.
- Fix: `except (TypeError, ValueError, OverflowError)` in `whole_number` (one line fixes all callers); optionally add `ArithmeticError` to the `except` tuples in `Toolbox.call`.

### PAK-9 [medium] [perf] Attachment extraction (PDF, Word, pictures, base64) runs on the event loop
- Where: `knowledge/attachments.py:159-210` (`prepare` -> `ingest.extract` at 189, `picture_frames` at 86-105 incl. `n_frames` and per-frame `convert`), `knowledge/ingest.py:298-321` (`pdf_text`, up to 500 pages), `:351-380` (`docx_text`, 10 MB XML tree); called synchronously by `api/chat.py:127` (`chat_request`), which `async def chat_stream` (`api/chat.py:177`) and `chat_once` (`:267`) call without `to_thread` (`api/dictation.py:113` also calls it, but dictation carries no files). The sibling route `POST /documents/extract` is a plain `def` (threadpool) and is fine.
- What: with 4 files and up to 34 MB per message (`MAX_TOTAL_BYTES`), a PDF of 500 pages through pypdf or a 30 MB animated GIF (PIL decodes frames in order to reach the sampled ones) takes seconds to minutes of CPU. Not timed here.
- Impact: one big attachment freezes every other client of the server (streams, approvals, Discord bot) while it is read.
- Fix: `chat_request`'s `prepare(...)` call and the base64 decode in `_files` go through `await asyncio.to_thread(...)` (make `chat_request` async or split the CPU part out).

### PAK-10 [medium] [security] `day_activity` shows reminders and automation-run summaries from conversations and automations the viewer may not read
- Where: `packs/history.py:428-436` (`_reminders`: `SELECT text, created_at FROM events WHERE kind = 'reminder'`, no conversation filter although `events.conversation_id` is set from `reminder.conversation_id` at `timekeeping/reminders.py:216`), `:438-450` (`_schedules`: lists `r.summary` of every run, no check of `a.local_only` or of the run's conversation); compare `:399-426` (`_tasks` filters `unreadable`) and `packs/automations.py:340-345` (`_hidden` shows a local-only automation only from a local-only conversation).
- What: the module docstring (`history.py:8-10`) and `docs/DECISIONS.md` line 24 say what a conversation nobody may read made "stays out too". Tasks and actions honour that; reminders and scheduled runs do not.
- Impact: a normal (cloud-model) conversation calling `day_activity` receives the text of reminders made in a local-only conversation and the `finish_run` summary of a local-only automation, so that content reaches a cloud provider. (Reminders made in an incognito conversation have `conversation_id = NULL` by design, `tools/time_tools.py:31`, and cannot be filtered this way.)
- Fix: add `AND (conversation_id IS NULL OR conversation_id NOT IN (SELECT id FROM conversations WHERE <hidden>))` to `_reminders`, and `AND a.local_only = 0` (viewer not local) plus the same conversation filter on `r.conversation_id` to `_schedules`.

### PAK-11 [medium] [perf] Day reading scans the whole `messages` table and does per-conversation CPU on the loop
- Where: `packs/history.py:198-207` (`_rows`) and `:480` (`activity` calls it again); `db/migrations/0001_initial.sql:130` (only `messages_path (conversation_id, active, id)`; no index on `created_at`, none added by later migrations); `packs/history.py:263-273` (mention scan); `:400` (`self.s.tasks.listing(None)` loads every task ever); `packs/tools.py:52-63` and `history.py:199-205` (`NOT IN (?, ?, ...)` with one placeholder per run conversation of the automation).
- What: `EXPLAIN QUERY PLAN` on the `_rows` query shows `SCAN m` (every message row, tool results included). `_part` then loops `index.by_name.items()` (one entry per note) with `stem in text` over up to 60,000 characters per conversation: measured 0.10 s (20,000 chars) to 0.25 s (60,000 chars) per conversation for 10,000 stems, all synchronous, so a 30-conversation day stalls the loop for 3-7 s. The `NOT IN` list grows by one variable per past run of the automation (SQLite's variable limit is 32,766), and `listing(None)` plus `_tasks`' `IN (...)` query break the same way for a very large task table.
- Impact: the daily recap (and any `day_conversations`) slows as history and vault grow; a per-run conversation automation that reads its own history eventually errors with "too many SQL variables".
- Fix: `CREATE INDEX messages_created ON messages (created_at)` (new migration); exclude the run conversations with a subselect on `automation_runs` instead of a placeholder list; build one compiled `re` alternation or check only `index.by_name` keys against a token set of the conversation text; move `_part` work to `asyncio.to_thread`.

### PAK-12 [medium] [bug] Note writes never take `GitSync.lock` (still present from 2026-10-21 `vault.py:237`)
- Where: `knowledge/vault/vault.py:261, 267, 273, 331, 426, 536, 551, 568` (all writes), `knowledge/vault/git.py:85` (the comment says "the vault takes it for every write", and no code in `knowledge/` does: `grep git.lock` has no hit), `git.py:224-232` (timer thread `push()` runs `pull --rebase --autostash`).
- What: `Vault._lock` is an asyncio lock; the push timer thread only takes the RLock. A pull-rebase with `--autostash` can run between `file.write_text(...)` and `git.commit(...)`, stashing and re-applying the half-committed file.
- Impact: rare, but it can leave the note edit out of its own commit or conflict on re-apply, reported as "Saved, but not committed".
- Fix: wrap write + commit in `with self.git.lock:` inside `asyncio.to_thread`, or make `push()` skip while a `Vault` write is in progress.

### PAK-13 [medium] [bug] A failing git history is reported as "no file that day" (still present from 2026-10-21 `packs/files.py:130`)
- Where: `packs/files.py:135-138` (`_workspace`) and `:166-172` (`_vault`) catch `Exception` and return `[]`; `:135` passes `check=False`.
- What: a timeout (120 s for `git_sync`, 90 s for `GitSync`), a locked index or a missing git all produce `[]`, and `catalogue` then answers "Aucun fichier créé, modifié ou reçu ce jour-là." (`:246`). Only an `info` log line remains.
- Impact: the daily recap writes "nothing done today" for the workspace or vault instead of saying the history could not be read.
- Fix: return a marker entry or add a line "(historique du vault illisible : <error>)" to the catalogue.

### PAK-14 [low] [bug] `_touch_updated` overwrites the line after an empty `updated:` (still present from 2026-10-21 `vault.py:348`)
- Where: `knowledge/vault/vault.py:393`: `re.sub(r"(?m)^(updated:\s*).*$", ...)`.
- What: `\s*` spans the newline. Reproduced: `"---\nupdated:\ntags: x\n---\nbody"` becomes `"---\nupdated:\n2026-11-27\n---\nbody"`, the `tags: x` line is lost. Runs on every `write_block`.
- Impact: front matter of a daily note loses a field.
- Fix: `[ \t]*` instead of `\s*`.

### PAK-15 [low] [bug] Reading notes with `read_text` rewrites CRLF to LF on any edit (still present from 2026-10-21 `vault.py:260`)
- Where: `knowledge/vault/vault.py:293` (`edit`), `:416` (`write_block`), `:533` (`daily`), each followed by `write_text`.
- What: text-mode `read_text` translates `\r\n`; the rewrite then changes every line of a CRLF note (Obsidian on Windows), so the git diff is the whole file.
- Fix: read with `open(file, encoding="utf-8", newline="")` (and write with `newline=""`).

### PAK-16 [low] [bug] `move()` corrupts invalid-UTF-8 notes and re-points links of other notes with the same name
- Where: `knowledge/vault/vault.py:555-568`.
- What: (a) `read_text(errors="replace")` then `write_text(updated)` replaces invalid bytes by U+FFFD in every note that holds a matching link (still present from 2026-10-21 `vault.py:465`). (b) `relink` rewrites every `[[old_name]]` and `[[old_full]]` link without checking that `old_name` is unique in the vault: with `Projects/Clara.md` and `Archive/Clara.md`, moving the first rewrites bare `[[Clara]]` links that meant the second; links differing only in case (`[[clara]]`) are not updated.
- Fix: skip files that fail strict UTF-8 decoding; when `old_name` is ambiguous rewrite only `[[old_full...]]` links; compare names case-insensitively.

### PAK-17 [low] [bug] `write_block` drops the rest of a note when the end marker comes before the start marker
- Where: `knowledge/vault/vault.py:418-421`: `if start in text and end in text: before, _, rest = text.partition(start); _, _, after = rest.partition(end)`.
- What: if `<!-- /clara:recap -->` appears before `<!-- clara:recap -->` (a hand edit), `rest.partition(end)` finds nothing, `after` is `""`, and everything after the start marker is replaced by the block.
- Fix: test `text.find(end, text.find(start))` and fall through to the append branch when the end is not after the start.

### PAK-18 [low] [bug] `GitSync.close()` has no caller; `Vault` has no `stop()` (still present from 2026-10-21 `git.py:260`)
- Where: `knowledge/vault/git.py:271-279`; `app.py:416-423` stops `s.vault` only through an optional `stop`, which `Vault` lacks.
- What: commits made in the last 5 s before shutdown are not pushed (the daemon timer dies); they stay "ahead" until the next vault write.
- Fix: add `Vault.stop()` calling `self.git.close()` via `to_thread`.

### PAK-19 [low] [bug] `vault_search` folder filter uses an unescaped `LIKE` and no separator
- Where: `knowledge/vault/vault.py:210-213`: `path LIKE ?` with `f"{prefix}%"`.
- What: `_` and `%` in a folder name are wildcards, and `Projects` also matches `ProjectsOld/...` (the prefix has no trailing `/`).
- Fix: `path LIKE ? ESCAPE '\'` with the prefix escaped (`escape_like` exists in `knowledge/projects.py:27`) and `prefix + "/"`.

### PAK-20 [low] [bug] The vault git token is read once at start
- Where: `knowledge/vault/__init__.py:29` (`token=s.secrets.get("vault_git_token") or ""`), `git.py:82,99`.
- What: a token set or rotated afterwards (`clara secrets set vault_git_token`) is ignored until restart; `connectors/setup.py` passes `brave_key=lambda: ...` for the same kind of late secret.
- Fix: pass a callable (`token=lambda: s.secrets.get(...)`) and read it in `_env()`.

### PAK-21 [low] [bug] `plan_set` washes the "written after outside content" mark when only the note changes
- Where: `packs/plan.py:160` and `:169`: `marked = {(text, note) ...}` and `outside: tainted or (text, note) in marked`.
- What: the module docstring (lines 11-13) says a mark is cleared only by a step whose text is new in a clean turn. Keyed on `(text, note)`, a clean-turn `plan_set` that repeats the same text with a different note marks the step clean though its text came from outside.
- Fix: key the mark set on `text` alone.

### PAK-22 [low] [security] The retention guard of `automation_update` parses a number out of text the model can write
- Where: `packs/automations.py:267` (`MORE`), `:284-295` (`_told`: `MORE.search(row["summary"])` takes the FIRST match), `:221-251` (`_change` puts the model's `prompt`/`name` text into the same summary).
- What: a prompt that contains the sentence "The next pass (within 10 minutes) deletes 99999 more conversation" makes `told` huge, so the later check `more > told` (`:390`) cannot trip. The real line is also on the card, so the owner can still see it; only the drift guard is defeated.
- Fix: take the last match (`findall(...)[-1]`) or anchor the pattern to the end of the summary.

### PAK-23 [low] [bug] `flag()` turns `1`, `"yes"`, `"1"` into `False` without telling the model
- Where: `tools/base.py:469` (`value is True or str(value).lower() == "true"`), used for every boolean of `packs/automations.py:125-126` (`enabled`, `local_only`, `announce`, ...) and `knowledge/vault/tools.py:121` (`replace_all`).
- What: `{"enabled": 1}` pauses an automation, `{"local_only": 1}` makes a non-local-only automation. The approval card shows the final values, so the owner can catch it; the model is not told.
- Fix: reject values that are neither a bool nor "true"/"false" with a `ToolError`.

### PAK-24 [low] [bug] Text extraction quirks (all still present from 2026-10-21)
- Where: `knowledge/ingest.py:383-391` (`decode_text`: non-UTF-8 becomes cp1252 with `errors="replace"`, no warning; 2026-10-21 `ingest.py:194`), `:370-379` (`docx_text` reads only top-level `w:p`/`w:tbl`, so content controls, headers, footnotes are silently dropped; 2026-10-21 `ingest.py:174`), `:263-277` (`clean_path` checks `..` before stripping control characters at 272, so `.\x01.` becomes `..`; 2026-10-21 `ingest.py:95`; the path is stored in the DB only, never used on disk).
- Fix: as listed in that audit.

### PAK-25 [low] [perf] `DOCUMENT_BLOCK` is quadratic on many unclosed `<document` openers (still present from 2026-10-21 `attachments.py:108`)
- Where: `knowledge/attachments.py:108`, used by `documents_in` (`conversation_files.py:68`, `mirror/text.py:96`) and `without_documents` (`agent/turn.py:574`, per history message at every turn).
- What: measured 240,000 characters of repeated openers: 10.9 s.
- Fix: bound the name/type groups and cap the scanned length, or find the closing tag with `str.find`.

### PAK-26 [low] [perf] Archive handling has no entry-count cap and holds the archive twice
- Where: `knowledge/ingest.py:424` (`archive.infolist()` for every entry; the skills parser caps entries, `unpack` does not), `:414-466` (up to `MAX_UNPACKED_BYTES` = 600 MB of text kept in `files`), `knowledge/github_snapshot.py:117-127` (`chunks` list plus `b"".join(chunks)`: up to 2 x 300 MB at once).
- Impact: a zip of hundreds of thousands of empty entries, or a large repository, costs hundreds of MB to over 1 GB of RAM on a worker thread.
- Fix: cap entries (e.g. 20,000) before building `entries`; write chunks into one `bytearray` or a `SpooledTemporaryFile`.

### PAK-27 [low] [bug] `seed()` is not atomic (still present from 2026-10-21 `daily_note.py:71`)
- Where: `packs/daily_note.py:95-108`: `automations.create`, `_legacy` (including `DROP TABLE recaps_legacy` at 85), then the `INSERT` of `SEED_KEY`, no transaction; `app.py:606` calls it unguarded.
- What: a crash in between creates a second "Bilan du jour" at the next start; an exception from `create` (name already taken) aborts start-up.
- Fix: wrap in `with s.db.transaction():` and catch `AutomationError` in `seed`.

### PAK-28 [low] [security] `read_created_file` and the vault tools give the gate the raw argument as target
- Where: `packs/tools.py:140-146` (`Action("", "read", "read", (ref,), ...)`), `knowledge/vault/tools.py:42-43` (`_target` = `"vault:" + str(arguments.get(key))`); the workspace tools use the cleaned path (`workspace/tools.py:42-50`).
- What: `fnmatch.fnmatchcase("ws:./secret/key", "ws:secret/*")` is `False`, so a mode line such as `refuse read ws:secret/**` does not apply to `ref="ws:./secret/key"` or `ws:secret//key`; for the vault a bare name (`vault:Secret`) does not match `vault:Private/*`. The default mode has no target lines, so this only affects modes the owner writes.
- Fix: use the cleaned workspace path and `Vault.find()`'s resolved path (when it resolves) as the target.

### PAK-29 [low] [duplicate] The "what did the person approve" lookup is written three times
- Where: `packs/automations.py:284-295`, `packs/deferred.py:149-157`, `packs/feeds.py:102-112`: each runs `SELECT ... FROM approvals WHERE tool = '<name>' AND args_digest = ? AND status = 'approved' ORDER BY id DESC LIMIT 1` and then parses the summary.
- Fix: one `Approvals.allowed(tool, arguments)` helper returning the row.

### PAK-30 [low] [duplicate] Two parallel lists of the pack tools that can drift
- Where: `app.py:149-172` (`static_tools()`: `*pack_tools(True), *automation_tools(), *feed_tools(), *deferred_tools(), *plan_tools()`) and `packs/tools.py:443-454` (`install`: the same five calls, with `pack_tools(s.vault is not None)`). Also the tool names of five packs are string literals in `packs/registry.py:101-143` and in `connectors/`, with no import-time check (I verified by hand that all 45 exist and are unique; no test asserts it).
- Fix: `packs/tools.py::all_tools(with_vault)` used by both; one test that every name in `PACKS` is in `static_tools()`.

### PAK-31 [low] [duplicate] Two parsers of `git log --name-status/--numstat` output
- Where: `knowledge/vault/git.py:301-349` (`changes`) and `:376-388` (`numstat`) versus `packs/files.py:101-126` (`_git_day`, which parses the same formats for the workspace); the numstat loop is line for line the same.
- Fix: make `_git_day` take a `GitSync`-like object (workspace has `git_sync`) or move the parsers to a shared helper.

### PAK-32 [low] [duplicate] Small helpers and constants implemented more than once
- `fence` (backtick run longer than any in the text): `knowledge/projects.py:129-132` and inline in `knowledge/attachments.py:153-154`.
- Human-readable size: `knowledge/projects.py:135` (characters), `workspace/store.py:60` (bytes), `connectors/mail.py:421` (`human`, bytes).
- Whitespace-collapse helpers: `packs/history.py:97` `_flat(text, limit)`, `packs/plan.py:35` `_flat(value)`, `knowledge/projects.py:125` `_one_line`, `gate/outside.py:29` `one_line`.
- `IMAGE_TOKENS = 1_200`: `knowledge/attachments.py:34` (unused) and `agent/estimate.py:9` (used by `agent/turn.py`).
- Tool-definition boilerplate between packs is modest: every pack already shares `Tool(...)`, `fixed(...)` and `acts_as`; the visible repetition is `fixed("read", "read", "history", lambda a: f"... {a.get('date') or 'the day'}")` three times (`packs/tools.py:325, 351, 360`) and a module `TARGET` constant per pack. Not worth a refactor on its own.

### PAK-33 [low] [dead] Unused code (zero callers in `src/` and `tests/`, checked by grep)
- `Packs.parse` (`packs/registry.py:257-262`).
- `GitSync.is_repository` (`knowledge/vault/git.py:131`), `GitSync.log` (`:282`), `GitSync.deleted_path` (`:404`), `GitSync.show` and its `COMMIT_RE` (`:27`, `:414`), `GitSync.exists_in_head` (`:419`); `init_repository` (`:423`) is used only by tests (its docstring cites a `/vault init` that does not exist).
- `Projects.totals` (`knowledge/projects.py:354`).
- `DayConversations.ids`, `.summarised`, `.notes` (`packs/history.py:159-165`; only `.text` is read, `packs/tools.py:100`), the `DayConversations` re-export in `packs/__init__.py`, and the always-`False` second return value of `FilesReader.read` (`packs/files.py:268-283`, ignored at `packs/tools.py:177`).
- `knowledge/attachments.py:34` `IMAGE_TOKENS` (see PAK-32).
- Doc drift: `knowledge/vault/tools.py:1` says "eight tools", `knowledge/vault/__init__.py:1` says "seven tools", `docs/NON-GOALS.md` says "Seven"; the code registers `open_second_brain` plus eight (`vault/tools.py:188-299`).

## Unconfirmed

- PAK-9 timings: the event-loop cost of a 500-page PDF through pypdf, a 10 MB docx XML tree and a 30 MB animated GIF was not measured; confirm with a timer around `prepare()` on such files.
- PAK-5 numbers come from an in-memory FTS5 table; on disk the absolute times will differ, the quadratic shape will not.
- `GitSync.commit` of `.trash/<path>` (`vault.py:274`) fails with "path is ignored" if the owner's `.gitignore` lists `.trash/`; this depends on the owner's vault and was not checked.
- `GitSync._env` copies the whole server environment plus the token header into every git child, including repository hooks (`git.py:96-108`); hooks are local to the clone, so this is only a risk if the clone's `.git/hooks` can be written by someone else. Not verified.
- The `Packs.parse` TypeError on an unhashable list item (`registry.py:262`) is moot while the function has no caller.
- Whether `Toolbox` callers other than `agent/turn.py:1135` (console, API modes tester) also let `OverflowError` out of `describe` (`console.py:516`, `api/modes.py:314`, `packs/deferred.py:118` catch `(ToolError, ValueError, TypeError)`): same fix covers them.

## Not covered

- The tool implementations declared by name in `packs/registry.py` but defined elsewhere (`connectors/mail_tools.py`, `connectors/tools.py`, `connectors/school_tools.py`, `tools/knowledge_tools.py` for `qcm`): only their gate classes, `required` fields and pack membership were checked.
- `automations/` itself (another reviewer), `api/vault.py`, `api/projects.py`, `api/chat.py` beyond the call sites cited, `agent/reader.py`, `secretscan.py` quality, `memory.facts.fts_query`, the web client.
- The test suite was not run, and no live git remote, model or Discord was used; ruff passes on the slice (`ruff check --no-cache src/clara/packs src/clara/knowledge`).
- `knowledge/ingest.py` constants tables (`IGNORED_*`, `BINARY_EXTENSIONS`, `LANGUAGES`) were skimmed, not audited.
