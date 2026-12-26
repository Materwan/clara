# Web client

## Findings

<a id="web-22"></a>
### WEB-22 [high] [bug] An automation can run before the form saves its mode

- **Where** — `web/src/pages/Automation.svelte:285-296`, `automations/service.py:194,481-488`.
- **What** — The form sends a POST or PATCH, then a separate PUT for a changed mode. Creation enables the automation by default and wakes the scheduler. If the PUT fails, the form shows an error and closes with the first write still in effect.
- **Impact** — An event between requests can start a run in the inherited mode on creation or the previous mode on edit. A failed PUT leaves that configuration active.
- **Fix** — Validate and store the mode together with the automation in one transaction. Keep the existing mode checks and wake the scheduler after commit.
- **To verify** — Delay the mode request, trigger an event, then fail the request. Check that no run can use the intermediate configuration. This finding comes from code review only.
