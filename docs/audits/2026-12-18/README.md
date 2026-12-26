# Audit — 2026-12-18

Targeted review of Clara v1.9.1 covering automation modes, shared conversations, the web form, task updates and reminders.

## Summary

- **Audited** — Clara `v1.9.1` at `9294d7869f0ae33c1aaa33de40858b297a9010f2` in a clean, independent checkout. The 13 later commits on `main` and local edits were excluded. All line numbers refer to the tag. Python paths start at `src/clara/`.
- **Findings** — 8 in total (high 3 · medium 5). Fix the three high findings before deployment. The review includes existing defects as well as changes since v1.9.0.
- **Verification** — Seven temporary regression tests reproduced seven findings with temporary SQLite databases and a simulated model. WEB-22 follows from reading the save and scheduling paths. No browser, live model provider or production data was used.
- **Still present from [2026-11-27](../2026-11-27/findings/automations.md)** — AUT-7 keeps its ID. This review rates it medium because the reproduction confirmed that an explicit reminder edit is lost.
- [Static checks and test results](static-checks.md) cover the tagged checkout.

## Index

| ID | Severity | Finding | Check |
|---|---|---|---|
| [AUT-18](findings/automations.md#aut-18) | High | A shared conversation keeps its old local-only setting | `test_local` |
| [AUT-19](findings/automations.md#aut-19) | High | Moving an automation leaves its conversation in the old project | `test_move` |
| [WEB-22](findings/web.md#web-22) | High | An automation can run before the form saves its mode | Code review |
| [AUT-20](findings/automations.md#aut-20) | Medium | A cancelled task reminder comes back | `test_cancel` |
| [AUT-7](findings/automations.md#aut-7) | Medium | Initial planning overwrites an edited reminder | `test_plan_edit` |
| [API-31](findings/api.md#api-31) | Medium | Reopening a task discards other edits | `test_reopen` |
| [API-32](findings/api.md#api-32) | Medium | A rejected move leaves other edits saved | `test_bad_move` |
| [PAK-34](findings/packs-knowledge.md#pak-34) | Medium | The daily note inherits a user mode's rules | `test_daily` |
