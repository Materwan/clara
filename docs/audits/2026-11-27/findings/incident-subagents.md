# Production incident: slow sub agents and the switch to the fallback model (2026-11-27)

Part: Clara server, release v1.8.1 in production. Added 2026-11-28 at the owner's request. Map of the parts involved: [codebase-map.md](../codebase-map.md), sections "Agent loop, models, memory, skills" and "Tool packs and knowledge".

## What was seen

In conversation `c067ae2d0f818765c`, the owner saw two things:
- Sub agents switched from the main model (`opencode-go:deepseek-v4.1-flash`) to the fallback (`opencode-go:glm-5.3`), as if the main model had not answered.
- Sub agents were very slow.

The owner suspected too many requests at once, with 4 sub agents in parallel, and asked whether the slowness came from the model or from the tools.

## Data

The data is read-only metadata, with no message text:
- the `clara.service` journal;
- one export run by the owner as the `clara` user: the conversation and its sub agents (times, roles, tool names and sizes), every `usage_log` row and every traffic-log line from 10:36 to 15:54 UTC.

It covers 33 sub agents (some nested two levels), 6,069 messages and 2,920 model calls:

| Kind | Calls |
|---|---|
| `subagent` | 1,524 |
| `reader` | 831 |
| `chat` | 270 |
| `followup` | 257 |
| `summary` | 32 |

Production settings at the time:

| Setting | Value |
|---|---|
| `CLARA_CHAT_SLOTS` | 10 |
| `CLARA_BACKGROUND_SLOTS` | 5 |
| `CLARA_IDLE_TIMEOUT` | 300 |
| `CLARA_ANSWER_BUDGET` | 1000000 |
| runtime `sub_agents_max` | 20 |
| runtime `fallbacks` | `["opencode-go:glm-5.3"]` |

**Method for the waits.** The logs record a call's total time only, and that total includes the wait for a slot (INC-4). The wait was therefore reconstructed: each pool's calls were replayed through first-come-first-served slots, 5 for the background pool and 10 for the chat pool. 2,649 of the 2,650 background calls fit that model exactly. Wait figures below come from this replay. Every other figure is read directly from the logs.

**Tool time.** A round's assistant message and its tool results are stored at the same instant, after the tools ran, so the messages cannot measure tool time. Tool time is measured instead as the gap between the end of one model call of a sub agent and the start of its next.

## Result

1. **The model switch was a rate limit, not a silent model.**
   - All 61 failed calls are HTTP 429 `rate_limit_error`, refused in 0.2 to 1.8 s. A silent model hits the 300 s first-token timeout instead.
   - They came in three bursts (UTC), each when a batch of sub agents started: 11:02 (14 refused), 12:11 (24) and 13:08 (23). In the minute before each burst, sub agents had sent 51, 95 and 57 model requests.
   - The main chat (kind `chat`) was never refused.
2. **The model was not slow.** Measured on the time a call actually ran, completion speed stayed between 62 and 97 tokens/s in every half hour of the day, peak included.
3. **The tools were not slow either.**
   - Between two model calls of a sub agent, the 1,144 gaps without a reader call had a median of 0 s (p90 3 s), 34 minutes in all.
   - The 283 gaps that contained a quarantined-reader call had a median of 48 s (p90 80 s), 338 minutes in all.
4. **The slowness was Clara's own queue for the 5 background slots.** Wait for a slot:

   | Calls | Wait | Running |
   |---|---|---|
   | Reader | 330 min (62% of its recorded time), median 25 s, p90 48 s, max 97 s | 199 min |
   | Sub agent | 130 min (34% of its recorded time) | 254 min |

   - The worst half hour was 11:00-11:30 UTC, with about 12 sub agents at once: background calls waited a median 30 s (p90 49 s).
   - At the same time the chat pool, 10 slots, had at most 10 calls and usually far fewer.

## Findings

### INC-1 [medium] [perf] The quarantined reader queues behind sub-agent turns in one 5-slot pool, so a tool step that needs it waits for other sub agents
- Where: `src/clara/agent/turn.py:1066` (`pool = "chat" if request.kind == "chat" else "background"`: kinds `subagent` and `followup` take the background pool); `src/clara/agent/reader.py:409` (`runner.complete(..., kind="reader")`, and `complete` always uses `pool="background"`, `agent/model.py:280-287`); `docs/DECISIONS.md:849` (sub agents in the background pool, on purpose).
- What: the decision on sub agents names one price only, that their model calls go one at a time when `CLARA_BACKGROUND_SLOTS` is 1. It does not say that the reader, which every read of outside or quarantined content needs, draws from the same pool. A sub agent's tool step therefore waits behind the model calls of the other sub agents, and its next model call waits again. One sub agent's work stretches the others'.
- Impact: in this incident, 330 minutes of reader waiting. Tool steps with a reader call took a median of 48 s, where the tools themselves took about 0 s.
- Fix: give the reader a pool of its own (or a reserved slot) so it never queues behind turns. Raising `CLARA_BACKGROUND_SLOTS` alone lowers the wait but sends more requests at once (INC-3).

### INC-2 [medium] [bug] The fallback is on the same provider account as the main model, so a rate limit refuses both, and sub agents fail
- Where: runtime setting `fallbacks = ["opencode-go:glm-5.3"]` with main model `opencode-go:deepseek-v4.1-flash`; `src/clara/agent/model.py:194` (`hand_over`), `src/clara/llm/retry.py` (429 is in `RETRY_STATUSES`, so it moves to the next model at once).
- What: OpenCode Go's limit applies to the account, not to one model. At 12:11:53 and 12:11:56 UTC `glm-5.3` was refused with 429 as well. The two sub agents of that batch then had no model left and ended `failed` (12:11:54 and 12:11:57).
- Impact: the fallback does not protect against the most common failure seen here, and a parallel batch can lose sub agents outright.
- Fix: put at least one fallback on another provider. Optionally, when the first model fails with 429, skip fallbacks of the same provider.

### INC-3 [low] [perf] A 429 is not paced: the refused round goes to the fallback at once and the next round asks the main model again at once
- Where: `src/clara/llm/retry.py:11` (429 is retryable), `src/clara/agent/model.py:194-201` (hands over in the same instant; no `Retry-After`, no pause); sub agents of a batch start together (several `delegate` calls of one round run at once: `parallel=True`, `agent/subagents.py:419`).
- What: each sub agent of a starting batch sends its rounds as fast as the model answers. Each refusal is followed at once by the fallback, and the next round by the main model again. Nothing slows the burst, so a burst produced 14 to 24 refusals in two minutes.
- Impact: more refusals, more fallback answers, and failed sub agents (INC-2), in exactly the situation where waiting a few seconds would have worked.
- Fix: on a 429, wait the provider's `Retry-After` (or a short backoff) before the next request to that provider, shared by all calls to it. Staggering the start of a batch also helps.

### INC-4 [low] [bug] The recorded duration of a model call, and the answer budget, include the wait for a slot
- Where: `src/clara/agent/model.py:145` (`begun = time.monotonic()`) is set before `:151` (`async with semaphore:`); `:206` (`budget.spent += seconds`), and the `usage_log.duration_ms` and traffic-log `ms` written from the same `seconds`.
- What: the time a call waits for a slot is recorded as model time and charged to the answer's `CLARA_ANSWER_BUDGET`.
- Impact:
  - The usage log and the live log showed queueing as slow inference. That is why this incident looked like a slow model, and why the waits had to be reconstructed.
  - With the default budget (900 s), a sub agent that waits long enough for slots runs out of budget without the model being slow. In production the budget is set to 1,000,000 s, so that did not happen here.
- Fix: start the clock after the slot is taken, and record the wait separately (a `wait_ms` in the traffic line and the usage row), so a slow model and a full pool can be told apart.

## Not covered

- The exact rate limit of the OpenCode Go plan: it was not looked up. The data only shows that 51 to 95 requests a minute from sub agents were refused.
- Whether `sub_agents_max = 20` was reached: at most about 12 sub agents ran at once here.
- Nothing was changed in production. The exported metadata and the probe script were deleted after the analysis.
