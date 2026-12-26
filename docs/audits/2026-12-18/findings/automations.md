# Automations and timekeeping

## Findings

<a id="aut-18"></a>
### AUT-18 [high] [bug] A shared conversation keeps its old local-only setting

- **Where** — `automations/setup.py:79-89`, `agent/turn.py:405-406`.
- **What** — Run an automation with `per_run=False` and `local_only=False`, turn on “Local only” and run it again. The shared conversation still has `local_only=False`. The update refreshes its packs and model only.
- **Impact** — The router reads the conversation's old flag and can still consider a remote provider. The test confirmed the flag used for routing. No remote call was made.
- **Fix** — Start a fresh conversation when the setting changes in either direction. Keep the old history under its original setting and check the flag passed to the router.

<a id="aut-19"></a>
### AUT-19 [high] [bug] Moving an automation leaves its conversation in the old project

- **Where** — `automations/setup.py:60-89`, `gate/modes.py:600-618`, `packs/registry.py:268-277`.
- **What** — Run a shared automation with no explicit mode in project A (`day_activity`), then move it to project B (`web`). The next run starts with B's packs. The conversation still belongs to A, so `with_mode` adds A's packs.
- **Impact** — The automation lists only B's pack, yet the simulated model received tools from both. The conversation still resolves A's mode.
- **Fix** — Detach the shared conversation when the project changes. Create the next one in the current project. Test moving between projects and removing the project altogether.

<a id="aut-20"></a>
### AUT-20 [medium] [bug] A task reminder cancelled while Clara writes it comes back

- **Where** — `timekeeping/tasks.py:699-703,730-737`.
- **What** — While the follower prepares a reminder, advance the clock one minute and call `update(..., reminders=[])`. The task stays open. The service detects the edit, finds no remaining reminders and calls `default_follow_up`.
- **Impact** — The user has stopped reminders, yet the task gets another one.
- **Fix** — After the wait, check that the original reminder is still due and present. Discard the stale result if the user removed it. Preserve an explicitly emptied queue.

<a id="aut-7"></a>
### AUT-7 [medium] [bug] Initial planning overwrites an edited reminder (still present from 2026-11-27)

- **Where** — `timekeeping/tasks.py:654-670`. See [the earlier finding](../../2026-11-27/findings/automations.md).
- **What** — While the initial planner is working, set the reminder to 22 October. Let the planner return 21 October. It checks that the task exists and replaces the queue with its own date.
- **Impact** — The saved reminder moves a day earlier without warning.
- **Fix** — Write the plan only if the task is still open and its revision is unchanged. The current timestamp has only second precision and can miss two edits in the same second.
