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

## Re-recording

The recorder runs a throwaway server in a temporary folder (a scripted model, no connector, no Discord) and writes what it answers:

```bash
uv run python scripts/sandbox_record.py full
uv run python scripts/sandbox_record.py empty
```

It never reads a real data folder or key. When the API changes, re-record: the diff of `fixtures/*.json` shows what the server now answers differently.

To add a route, add a line to the list in `scripts/sandbox_record.py` (the query string is part of the key, sorted by name) and re-record.
