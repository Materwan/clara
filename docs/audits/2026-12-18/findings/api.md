# Task API

## Findings

<a id="api-31"></a>
### API-31 [medium] [bug] Reopening a task discards other edits

- **Where** — `api/time.py:154-168`.
- **What** — Send `{"status":"open","title":"New"}` to `PATCH /v1/tasks/{id}` for a completed task. The handler skips `update` and passes only the reminders to `reopen`.
- **Impact** — The task reopens with its old title. The same branch skips the description, deadline and targets.
- **Fix** — Validate and apply all supplied fields on reopening, or reject unsupported combinations before writing.

<a id="api-32"></a>
### API-32 [medium] [bug] A rejected move leaves other edits saved

- **Where** — `api/time.py:157-177`.
- **What** — Rename a task and set its own ID as `parent_id` in the same PATCH. The handler saves the title before `move` rejects the parent.
- **Impact** — The API returns 422 but the new title persists.
- **Fix** — Validate the proposed move and field changes together, then commit them in one transaction. Keep model calls outside the transaction.
