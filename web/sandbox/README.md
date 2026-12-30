# Design sandbox

The web client without the Clara server: `npm run sandbox` (in `web/`) starts the Vite dev server with the `/v1` API answered from recorded fixtures. Use it to look at the site's design and try its interactions; the core behaviour is not tested here (that is the staging instance's job).

```bash
cd web
npm run sandbox              # http://127.0.0.1:5173
```

Open `http://127.0.0.1:5173/?scenario=full` (a few conversations: pinned, active, archived) or `?scenario=empty` (a fresh server). The choice is kept in a cookie until the next `?scenario=`.

## What works

- Every page the recorder covers answers with the status and body the real server gave.
- New conversations, sent messages (with the recorded reply), renames, pins and archives are kept in memory until the dev server restarts. A reload shows them again.
- Live events are not sent (only the server state), so the rail does not update by itself the way it does with the real server: reload to see a change made by another source.
- Anything else that writes (`POST`, `PUT`, `PATCH`, `DELETE` outside conversations) answers `{}` and is logged as `write ignored`. Nothing else is kept.
- A message sent in the `empty` scenario gets the replies recorded in `full`.

A GET that was never recorded answers 404 and is logged as `not recorded`: run the recorder to add it.

## Files

- `mock-api.ts`: the Vite plugin, loaded only under `--mode sandbox`. The production build never includes it (`npm run build` does not load it).
- `fixtures/full.json`, `fixtures/empty.json`: written by the recorder; read on each request, so re-recording shows on the next reload.
- `fixtures/contract.json`: written by the recorder too, not served by the sandbox (see *The API contract*).

## The API contract

The recorded answers are the one contract of the web site, the island and the phone. `contract.json` holds a sample of what they read, with the lists filled; `full.json` and `empty.json` are held to it as well.

- `routes`: `"<METHOD> /v1/path[?query sorted by name]"` → `{"status", "body"}`. A name in braces (`{approval}`) stands for an id.
- `events`: the events of chat answers (`POST /v1/chat/stream` and a run that is followed), each with its `type`. The items of `GET /v1/events?limit=8` are the items of the event stream.
- Ids, dates, durations and paths are stand-ins. Conversation lists are sorted by title, not as the server orders them.

Two tests keep it true:

- `tests/test_api_contract.py` records everything again and fails when a shape differs: a key added or gone, or a value of another type (`int` and `float` are both `number`). Values are not compared.
- `web/tests/contract.test.mjs` (run by `scripts/build-web.sh`) checks the types the site declares in `src/lib` against the samples. Add a line there for a new type.

**The island and the phone** (repository `clara-companion`) do not read these files yet. To use them, copy `contract.json` from the release of Clara they target into their tests, and feed its `routes[...]` bodies and `events` to the code that maps them (`clara-map.ts`, `ClaraMap.kt`), in place of hand-written answers. A later copy whose diff removes a key or changes a type is a change they must follow.

What it does not hold:

- The stream's framing (`data:` and `id:` lines, keepalives), its first `server` event, the `channel` added for the Discord bot, and the event kinds `reminder`, `alert`, `alert_resolved`, `server`, `schedule`, `task`, `update`, `ask`.
- The chat events `compacting`, `compacted`, `warning`, `retrying`, `discarded`, `interjection`, `goal_turn`, `goal_state`, `file`.
- `/v1/discord/*`, `/v1/clients/heartbeat`, the vault (off here), releases, the log stream, the console, one workspace file or commit, and most writes.
- The items of lists that stay empty here: feeds, booked calls, backups, workspace and automation runs, project files and sources, vault notes, GitHub repositories, mail senders, past alerts.
- A value that is `null` in every sample is held as `null`: its other type is not in the contract.

## Re-recording

The recorder runs a throwaway server in a temporary folder (a scripted model, no connector, no Discord) and writes what it answers:

```bash
uv run python scripts/sandbox_record.py            # all three
uv run python scripts/sandbox_record.py contract   # or full, or empty
```

It never reads a real data folder or key. When the API changes, re-record: what changes at each run is replaced by fixed values, so the diff of `fixtures/*.json` shows only what the server now answers differently (a new release still changes `version`).

To add a route, add a line to `record_pages` (or `seed_contract` for a sample) in `scripts/sandbox_record.py` (the query string is part of the key, sorted by name) and re-record.
