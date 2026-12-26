# Static checks — 2026-12-18

Checks ran in the [audited checkout](README.md) with the existing local dependencies.

| Check | Command | Result |
|---|---|---|
| Ruff | `ruff check src tests` | Passed |
| Python | `python -m pytest -q` | 2,371 collected · 2,368 passed · 2 skipped · 1 expected failure |
| Web tests | `npm test` in `web/` | 15 passed |
| Svelte | `npm run check` in `web/` | 0 errors · 0 warnings |

The initial sandbox run stalled on the first Python test. The rerun outside the sandbox had a three-minute limit. The totals count the first 417 tests from that run and the remaining 1,954 from eight completed batches, counting each test once. The expected failure is ITS-2 in `tests/test_twin_tables.py`, which checks the answers sent by the island client.

Seven additional tests in a temporary `tests/test_revue.py` asserted the intended behaviour. All seven failed on the tag as described in the [index](README.md). These checks are separate from the shipped suite. The findings give the reproduction steps. Temporary tests and raw logs stayed outside the repository.
