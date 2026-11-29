# Automations, timekeeping, events, mirror

Part: Clara server. Map of this slice: [codebase-map.md](../codebase-map.md).

## Findings

### AUT-1 [medium] [bug] A cron or date that falls in the spring-forward gap is silently never run
- Where: `automations/service.py:913` (`held = [due for due in dues if trees.evaluate(...).ok]`), `automations/tree.py:345` (`once`: `local == datetime.fromisoformat(node["at"])`) and `:349` (`cron.matches(local)`); the instants come from `tree.py:next_instant` -> `cron.py:next_instant` -> `timeutil.resolve_local` (documented to move a missing minute forward).
- What: `next_instant` resolves `30 2 * * *` on 2026-03-29 (Europe/Paris) to 03:30 local, but `_due_instants` then re-evaluates the tree on that instant's wall clock (03:30), where the node says hour 2, so `ok` is False and the instant is dropped. No run, no `missed` row, no notice. Repro (real service, clock jumped to 29 March 09:00): `next_at` showed `2026-03-29 03:30:00+02:00`, `automation_runs` stayed empty, `next_at` moved to 30 March. Same for `once` at `2026-03-29T02:30`. `tests/test_tree.py:164` only checks `next_instant`, not `_due_instants`.
- Impact: every automation at a time inside the DST gap (a nightly 02:00 or 02:30 job is the typical case) skips one day a year, and the owner is told its next run is 03:30. A `once` date in the gap never fires.
- Fix: do not re-test the instant node that produced the instant: have `instants_between` return the naive wall-clock minute (`found` before `resolve_local`) and evaluate the tree on that, or add an `evaluate(..., instants_hold=True)` flag used only by `_due_instants`. Add a test through `fire_due` with a clock around 2026-03-29.

### AUT-2 [medium] [security] The closing turn of a waiting run loses the run's taint and tool allow-list
- Where: `automations/setup.py:152-166` (`close_run`), compare `setup.py:113-130` (`run_automation`), `setup.py:171-190` (`limits_of`) and `agent/turn.py:1733` (the only place `Agent.restrictions` are applied, in `followup`).
- What: `close_run` builds `ChatRequest(message=CLOSING, conversation=<the run's conversation>, mode="unattended", …)` with no `tainted` and no `only_tools`. The restrictions that make a run safe (`tainted=is_tainted(events)`, `only_tools=tools_for(...)`) are request fields, not conversation state, and `limits_of` is only consulted for the follow-up after an approval. The conversation itself is tainted only if a tool that `taints` ran in it (`Agent._read_untrusted`), nothing marks it for "an event started this run". The conversation's first message still holds the `<event>` text.
- Impact: an event automation that can ask (`ask_person` pack) and whose question is not answered (or whose `overlap` is `replace`) is finished by an untainted, unrestricted turn: the conversation's whole packs are offered (the allow-list is gone) and the mode's `(if tainted)` verdicts do not apply, while the model re-reads attacker text from a mail, pull request or feed item. The gate still asks for what the mode asks for, so this widens what an injection can do silently (workspace/vault writes, `remember`, etc.), it does not bypass the floor.
- Fix: `**limits_of(s, run["conversation_id"])` in the `ChatRequest` of `close_run`; better, also make taint a property of the conversation (see AUT-3).

### AUT-3 [medium] [security] Text a stranger wrote outlives the run: it becomes the conversation title and stays readable by tools that do not taint
- Where: `automations/setup.py:70-74` (title `f"{automation.name} — {events[0].title}"`), `automations/setup.py:113-130` (nothing calls `s.conversations.taint(...)` for an event-started run); readers: `tools/memory_tools.py:155-163` (`search_history`, `taints` not set), `packs/history.py:127` and `:262-270` (`day_conversations`/`read_conversation`, no taint), `memory/conversations.py:794-806` (`search` excludes only incognito and the current conversation).
- What: for a mail the title is `f"{sender}: {subject}"[:300]` (`connectors/mail_watch.py:46`), for a pull request `"{repo} #n opened: {title}"`, for a feed item the publisher's title. With the quarantined reader on, the mail run's messages carry only the reader's gist, but the title still carries the sender's subject; for GitHub, feed, school and custom events (and mail with the reader off) the raw `<event>` JSON is also stored as the first user message. `search_history`, `day_conversations` and `read_conversation` print titles and excerpts of every non-incognito conversation into any turn without tainting it (the daily-note schedule, an untainted instant run with vault tools, lists `day_conversations` in its packs: `packs/daily_note.py:26`).
- Impact: a mail subject (reader on) or a PR body (any) reaches a clean chat turn or the daily-note run as text the model reads next to the owner's request, past the quarantine and the taint rule. Needs the owner to have a per-run event automation and the stranger's words to match a later search or fall on the day read.
- Fix: in `run_automation` build the title from `kind`/`id` only (`f"{automation.name} — {events[0].kind} #{events[0].id}"`) and, when `request.tainted`, call `s.conversations.taint(conversation_id, "started by an event")` (the existing `conversation_taint` row also fixes AUT-2 for the owner's reply). Then have `search_history`/`read_conversation`/`day_conversations` call `context.taint(...)` when a result comes from a conversation with a `conversation_taint` row (other slice).

### AUT-4 [low] [bug] `catch_up` "latest"/"digest" for instants runs the oldest instants of a long outage, not the newest
- Where: `automations/tree.py:244` (`instants_between`; keeps the first `limit` instants) used by `automations/service.py:906` with `MAX_BACKLOG = 31`, then `service.py:913-925`.
- What: with more than 31 missed instants the first 31 (oldest) are kept and the rest only counted (`more`). Repro: `* * * * *`, `catch_up="latest"`, clock jumped 2 h: the one run planned was due `10:31` (89 minutes stale); the note says "89 more instants were not looked at". The newest and every "fresh" (< 1 h) instant were never considered.
- Impact: a frequent cron after an outage runs a stale instant instead of the latest, and skips the current one; `catch_up: latest` does not mean latest.
- Fix: when `more > 0`, ask `instants_between` for the last `limit` instants instead (walk from `until` backwards is not possible with cron, so keep a `deque(maxlen=limit)` in the loop).

### AUT-5 [medium] [bug] Reminder and task notification published after the state is committed: a failing `publish` loses it (still present from 2026-10-21 `reminders.py:165` and `tasks.py:651`)
- Where: `timekeeping/reminders.py:203-216` (row deleted/rescheduled, then `self.events.publish("reminder", …)`), `timekeeping/tasks.py:741-747` (queue emptied and `reminders_sent` incremented in a transaction, then `self.events.publish("task", …)`).
- What: the order is unchanged since the last audit. `publish` does two SQL statements and can raise (database locked after `busy_timeout`, a JSON encode error in `payload`); the reminder is already gone or moved on and the exception aborts the pass (the loop backoff then retries the other due items, not this one).
- Impact: a one-shot reminder or the last task reminder is lost with no notification.
- Fix: publish inside the same transaction (the events table is the same DB) or publish first and delete after (at-least-once), as `DeferredCalls._finish` does with its notice.

### AUT-6 [medium] [bug] Task positions: the first sibling gets 0 and every later sibling gets 0 too (still present from 2026-10-21 `tasks.py:429`)
- Where: `timekeeping/tasks.py:489-495` (`last = … MAX(position) … or 0` then `last + 1 if last else 0`).
- What: `MAX(position)` is NULL (no sibling) and 0 (one sibling at 0) both become `last = 0`, which is falsy, so every new sibling is inserted at 0. `siblings()` sorts top-level tasks by `position` only (`tasks.py:215`), so the order is the (reminder-time) order of `listing(None)`; `move()` renumbers from 1 and mixes the two schemes.
- Impact: new top-level tasks are not at the end of the list; order changes as reminders change.
- Fix: `last = …[0]` (keep None) and `0 if last is None else last + 1`.

### AUT-7 [low] [bug] `Tasks._plan` writes the model's reminders over an edit or completion made while it was thinking (still present from 2026-10-21 `tasks.py:579`)
- Where: `timekeeping/tasks.py:654-672` (`_set_reminders(task.id, picked, now)` after `await asyncio.wait_for(self.planner(...), 30)`), versus `fire_due`/`_send` which compare `updated_at` (`tasks.py:705`, `edited=`).
- What: only `self.find(task.id) is None` is checked. A `complete()` (reminders deleted) or `update(reminders=…)` during the 30 s planning is overwritten; a done task gets a queue again.
- Fix: capture `task.updated_at` before the await and skip if `find(...).updated_at != captured` or status is not open.

### AUT-8 [low] [bug] A live listener drops an event that a worker thread published out of order (still present from 2026-10-21 `events/store.py:88`; the thread-safety half is fixed by `_hand`)
- Where: `events/store.py:106-143` (`publish`: insert, `get`, `_hand` with no lock) and `:210` (`if event.id <= seen: continue`).
- What: thread A inserts id 11 and is descheduled, the loop thread publishes id 12 and hands it at once (`put_nowait`), then A's `call_soon_threadsafe` delivers 11; the stream has `seen = 12`, drops 11, and the client's cursor moves past it, so it is lost for that token even after a reconnect.
- Impact: rare lost notification (alerts, vault and git-timer events come from threads).
- Fix: do insert + hand under `self.db._lock` and always deliver with `call_soon_threadsafe` (FIFO), or have the stream re-read `after(seen)` when it sees a gap.

### AUT-9 [low] [bug] `Automations._start` can leave a run marked `running` with no task
- Where: `automations/service.py:1083-1095`: the row is set to `running`, then `self.late(...)` is called unguarded, then the task is created.
- What: `late_alert` (`ops/upkeep.py`) calls `alerts.raise_`, which publishes events; if it raises, `fire_due` fails after the row left `queued`, nothing runs it, `_running` has no entry, and only `recover()` at the next start fixes the row (it is then re-run, possibly very late). `DeferredCalls.fire_due` wraps the same call in `try/except` with a comment explaining exactly this failure (`deferred.py:311-316`); reminders (`reminders.py:219`) and tasks (`tasks.py:705`) call it unguarded too.
- Fix: same guard in the three other loops, or move the late alert after `create_task`.

### AUT-10 [low] [bug] The retry pause of a run does not end when the server stops
- Where: `automations/service.py:1113-1118` (`asyncio.sleep(RETRY_WAITS[attempt - 1])`, 60 s then 300 s), `ops/lifecycle.py:busy` (`automations.firing` is true while `_running` has the task).
- What: `Stopping` is checked before and after the sleep, not during. A stop (update/restart) during a model outage waits the whole drain (`CLARA_DRAIN_SECONDS`, 120 s) for a run that is only sleeping, then cuts it.
- Fix: wait on an event set by `stopping`/`wake` (`asyncio.wait_for(self._stop_event.wait(), seconds)`), or sleep in 1 s slices checking `self.stopping`.

### AUT-11 [low] [perf] Run rows of shared-conversation automations are never pruned; events of waiting runs are not protected; old migration copies stay forever
- Where: `automations/service.py:1436-1458` (`prune`: runs are deleted only when `conversation_id IS NULL`; protected events are those of `status IN ('queued','running')`), `memory/retention.py:156-180` (the shared conversation is "not in scope"), `db/migrations/0032_automations.py:215` (`CREATE TABLE legacy_… AS SELECT *`).
- What: every `ok`/`failed` run of a `per_run = false` automation (the default for instants) keeps `conversation_id` = the shared conversation, so its row survives for good; `describe()` counts runs per automation on every listing. A 5-minute cron adds ~100k rows a year. Separately, `prune`'s docstring says events "not wanted by a run still waiting" are kept but `waiting` is not in the filter (also in `sources.py:revoke` and `_trim`), so a run waiting more than 30 days loses its events (and, through `limits_of`/AUT-2 fixes, its taint). `legacy_schedules`, `legacy_schedule_runs`, `legacy_triggers`, `legacy_trigger_runs`, `legacy_ids` have no reader anywhere (grep) and keep old prompts and summaries forever.
- Fix: delete finished run rows past `retention_days` whatever their conversation (the link is only needed while the run is live), add `'waiting'` to the three protected-event filters (one shared helper), and drop the `legacy_*` tables in a later migration.

### AUT-12 [low] [security] A GitHub webhook delivery can be replayed with a fresh `X-GitHub-Delivery`
- Where: `automations/sources.py:506` (`key = delivery or ""`), `connectors/github_events.py:175,207` (`replace(built, source=origin, key=delivery)`), `sources.py:511` (`from_webhook(..., iso(now))`: a push gets `occurred_at = now`).
- What: the HMAC covers the body only; the dedupe key is the unsigned header. Anyone who holds one valid signed body (a leaked delivery log, a proxy) can re-post it with a new delivery id: each post is a new event, and a replayed push looks brand new (not a backlog). Limits: 60 events a minute per source, `max_per_hour` per automation, the run is tainted.
- Fix: key on content as the poll does (`repo:branch:after` for a push, `repo#number:action:time` for a pull request) and keep the delivery id only as a second unique value.

### AUT-13 [low] [bug] `automations.test` with a sample event whose `occurred_at` is not a date answers 500
- Where: `api/automations.py:227-229` (`occurred_at=str(sample.get("occurred_at", ""))`, `data=dict(sample.get("data") or {})`) -> `automations/service.py:_arrival` (`parse_iso(event.occurred_at)`).
- What: `ValueError` from `fromisoformat` (or from `dict("text")`) is unhandled, so the page's Test shows "Something went wrong on the server".
- Fix: validate in the route (422), as `at` already is.

### AUT-14 [low] [bug] A run cut by a stop in a shared conversation is never recognised as "did nothing"
- Where: `automations/service.py:1121-1135` (`did_something`: any non-user message in the conversation), `:1167-1183` (`_cut`).
- What: with `per_run = false` the conversation holds earlier runs' messages, so `began` is always true; with `rerun_interrupted = false` (the default for event triggers, or chosen) a run that was cut before doing anything is marked `interrupted` instead of started again.
- Fix: count messages after the run started (`created_at >= started_at`) or record the message count at start.

### AUT-15 [low] [bug] The startup of the server fails if the monthly restore reminder is missing and 200 reminders exist
- Where: `app.py:397` (`s.reminders.ensure_system(...)`, unguarded in the lifespan) -> `timekeeping/reminders.py:121` (`ReminderError` at `MAX_REMINDERS`).
- What: system reminders are hidden from the tools (`tools/time_tools.py:41,48`) but `DELETE /v1/reminders/{id}` (`api/time.py:55`) can remove it; with 200 other reminders the next start raises inside the lifespan (crash loop, launcher rollback).
- Fix: `contextlib.suppress`/log around `ensure_system`, and let it bypass the cap (`system=True`).

### AUT-16 [low] [duplicate] Parallel code that can drift
- `Automations.tools_for` (`service.py:291`) and `Automations.effective_tools` (`service.py:621`): the same "list, else packs, else read tools of the kinds + notify" rule, once over event kinds, once over the automation's kinds.
- `Automations._notify` (`service.py:1195-1210`) and `_notify_text` (`service.py:1431`): the same `fill(automation.prompt or self.template(kind), {"title": …, **data})` three times.
- "Events a live run holds" SQL, three copies with the same incomplete status list: `service.py:1441` (`prune`), `sources.py:388` (`revoke`), `sources.py:530` (`_trim`).
- The late-alert block four times: `reminders.py:219`, `tasks.py:705`, `deferred.py:311` (guarded), `service.py:1090` (see AUT-9).
- Tool wording table `mirror/text.py:19-69` (`LABELS`, 53 names) versus `web/src/lib/tools.ts` NOTES: 28 tool names the web knows are missing in `LABELS` (all `mail_*`, `automation_*`, `deferred_*`, `plan_*`, `folder_*`, `skill_run`, `feed_follow`, `ask_questions`), so Discord shows "mail search ×3" where the web says "Searched your mail for". The docstring says the two read the same.
- `events/routing.py:CHANNELS` repeats the bot's four channels.

### AUT-17 [low] [dead] Unused code
- `automations/tree.py:129` `_is_event` (no caller, no test), `automations/sources.py:61` `PROOFS` (never read; `proof` is compared to literals), `mirror/text.py:70` `MAX_LINE` (never read), `Automations.wait_running` (`service.py:1247`, only tests call it), the `legacy_*` tables (AUT-11).

## Unconfirmed

- `DueLoop.wake()` (`asyncio.Event.set`) is called from threadpool handlers: `api/automations.py:121` (`add_automation` is `def`, `create()` wakes), `api/time.py:38,55,76,181` (`add_reminder`, `cancel_reminder`, `cancel_deferred`, `delete_task`), while `change_automation`/`delete_automation` are `async` "because it wakes the server's loop". It most likely works because the finished request wakes the selector, but it is the same class of problem the 2026-10-21 audit listed for `Events`. Confirm with `PYTHONASYNCIODEBUG=1` or by measuring a new reminder's wake time under an idle loop.
- Hourly upkeep (`ops/upkeep.py:175-183`) runs `events.prune`, `usage.prune`, the audit delete, `web_sessions.prune`, `deferred.sweep`, `automations.prune` in one function: a persistent exception in an earlier step stops the later ones every hour. Not triggered by anything seen; would be confirmed by a failing `usage.prune`.
- `Mirror._turns()` rebuilds a whole conversation (`mirror/service.py:_turns`) on every `Watch._finish` (`answer_of`) and in `_entry` for each changed conversation of every `sync`; every non-local-only chat is mirrored (`MAIN` place), so the cost grows with conversation length on the event loop at each turn end. Not measured; confirm with a 3,000-message conversation.
- Cron `*/n` in the day-of-month field is treated as restricted (OR with the weekday), Vixie cron treats any field that starts with `*` as a star (AND). A choice rather than a bug; the file's docstring says "neither is `*`".
- `limits_of` (`setup.py:171`) takes the latest run of the conversation: for a shared conversation mixing an event run and an instant run, an approval raised by the earlier run is followed up with the later run's (untainted) limits.
- `Reminders.fire_due` publishes only after every due reminder's announcement finished (`asyncio.gather`), so one slow model call delays all of them up to `CLARA_REMINDER_AI_TIMEOUT` (60 s). Documented behaviour, not a defect unless the owner wants reminders first.
- `set_trusted` (`sources.py`) changes `tainted` for runs already queued from events stored before the change (`is_tainted` reads the kind at run time).

## Not covered

- No live run of the server, no model, no Discord, no pytest (it writes `.pytest_cache` in the repo). Behaviour claims come from reading plus three scratch repros (DST gap through `Automations.fire_due`, `catch_up=latest`, `timeutil.next_local` on month ends/leap years/fall-back, which were all correct for reminders).
- Callers outside the slice were read only as far as needed: `api/automations.py`, `api/event_sources.py`, `api/door.py`, `api/discord.py`, `agent/turn.py` (taint and restrictions), `tools/base.py` (`call_booked`), `packs/deferred.py`, `packs/history.py`, `memory/retention.py`, `ops/lifecycle.py`, `ops/upkeep.py`, the pollers' event builders. The Discord bot side of the mirror (`clara_discord/mirror.py`), `packs/automations.py` and the gate were not reviewed.
- Checked and held: RE2 filters (linear time, 500-char patterns, 10 fields), escaping of event JSON in prompts (`<`/`>` escaped, attributes come from fixed kinds/validated slugs), one transaction for events + runs + cursor, `instants_between` cost (19 ms for a 60-day gap), cron `L`/leap-day/`SEARCH_DAYS`, unique `(source,key)`, source rate/failure limits and the 64 KB body limit on the door, booked-call claim (`UPDATE … WHERE status='pending'`) and `recover` (never re-run), the dueloop retry backoff (fixed since 2026-10-21).
