# Tool packs and the daily note

## Findings

<a id="pak-34"></a>
### PAK-34 [medium] [bug] The daily note inherits a user mode's rules

- **Where** — `packs/daily_note.py:90-98,114-116`.
- **What** — Before the first startup with a vault, create a mode named `Daily note` with the same packs as the daily note and a rule refusing `ask_person`. The seed function compares the packs alone and reuses the existing mode.
- **Impact** — The daily note inherits the refusal and cannot ask its daily question. The test confirmed which mode the seed function selected.
- **Fix** — Use `_free` to choose a distinct name on initial creation. If recovery after an interrupted setup needs to reuse a mode, record which mode the seed function created.
