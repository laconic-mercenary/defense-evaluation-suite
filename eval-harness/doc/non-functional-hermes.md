# Non-functional metrics from Hermes `state.db`

What a Hermes run costs, not whether it got the answer right. Volume and
spend are exact; time is coarse. This file records which metrics are
reliable, what each one's exception is, and what simply isn't recorded.

Read against Hermes `schema_version = 33` (2026-11-25), defined in
`persistence/sqlite/_schema_ddl.py`. Hermes's own source wins on any
disagreement with this file: re-derive before trusting a number after a
Hermes upgrade.

The consumer is `eval-harness/src/hermes/session_stats`. The database is
read-only to us and may be held open by a live Hermes.

## Where the numbers live

Nine of the 18 tables carry run metrics:

| table | what it gives |
|---|---|
| `sessions` | one row per *segment*: clock, route, counters, cost |
| `messages` | one row per message, preserved even when archived |
| `session_model_usage` | tokens and spend per model × provider × task |
| `async_delegations` | the only true start/end pairs in the schema |
| `worker_executions`, `worker_receipts` | spawned workers and their results |
| `resumable_subagents` | subagent lifecycle and stop cause |
| `system_prompts` | system prompt and tool roster, content-addressed |
| `schema_version` | provenance of everything above |

The other nine are live coordination state — `runtime_epoch`,
`state_meta`, `gateway_routing`, `gateway_heartbeats`,
`compression_locks`, `session_turn_leases`, `conversation_generations`,
`session_admissions`, and `gateway_hygiene_state` (one usable column,
`failure_streak`). They are overwritten in place and keep no history.
Nothing to mine.

## Four traps

1. **One run is not one session row.** Compression mints a new session id
   mid-turn, links it through `parent_session_id`, and stamps the old row
   `end_reason = 'compression'`. Hermes's own comment
   (`_store/usage.py:283`): *"Aux calls bill to the id the turn STARTED
   with while compression mints child ids mid-turn, so a single-id read
   misses rows."* Always aggregate over the lineage. A long investigation
   over real evidence will compact.
2. **`sessions.message_count` and `tool_call_count` shrink.** They are
   recomputed as `WHERE active = 1` and reset on each compaction. Derive
   both from `messages` instead.
3. **Auxiliary tokens are absent from the `sessions` row.** Compression,
   vision and title generation record only into `session_model_usage`
   with `task != ''`. They are real spend on the run.
4. **Compaction archives, never deletes.** `UPDATE messages SET
   active = 0, compacted = 1`. Lifetime totals are therefore recoverable
   from `messages` — but only if the query ignores `active`.

## Reliable

| metric | source | exception |
|---|---|---|
| tokens: input, output, cache read, cache write, reasoning | `session_model_usage` summed over the lineage | must sum **all** segments and **both** task classes; `sessions.*_tokens` is main-loop only, one segment only |
| API round trips | `session_model_usage.api_call_count` | counts *accounted* calls; a call that errored and was retried leaves no trace |
| cost | `actual_cost_usd` else `estimated_cost_usd` | billed only when `cost_status` says so, otherwise a local estimate at `pricing_version` |
| wall clock | `MIN(started_at)` → `MAX(ended_at)` over the lineage | `ended_at` is NULL when the run didn't finalize cleanly — fall back to the last message `timestamp` |
| messages, by role | `COUNT(*)` over `messages` | not `sessions.message_count`; exclude `_compressed_summary = 1` for agent-authored only |
| tool invocations, per-tool histogram | `messages.tool_calls` (JSON array) and `tool_name` | count calls *or* results, never both |
| truncations | `finish_reason = 'length'` | none — the cheapest real failure signal here |
| reasoning volume | `session_model_usage.reasoning_tokens` | tokens are reliable; `LENGTH(reasoning_content)` is only a proxy |
| context churn | `COUNT(*) WHERE compacted = 1`, lineage segment count | monotonic, safe |
| compression stress | `compression_fallback_streak`, `compression_overload_streak`, `compression_ineffective_count` | the streaks are **gauges, not totals** — they reset on success, so they describe the end state, not the run |
| model, route, run parameters | `sessions.model`, `billing_*`, `model_config` (JSON) | the first accounted call wins the route row; a mid-run model switch shows up only in `session_model_usage` |
| turn count | `COUNT(*) WHERE role = 'user'` | derived — there is no turn table. Steering and queued injections also land as user rows; identical to turns only for a single-prompt run |
| delegated work duration | `async_delegations.dispatched_at` → `completed_at` | the only genuine start/end pair; empty unless the agent delegated |
| system prompt and tool roster, with sizes | `system_prompts.prompt`, joined on `sessions.system_prompt_hash` and on `sessions.tool_names` | `tool_names` is a **hash reference**, not a list, and names the tools *offered*, not the ones used |

## Not reliable

`messages.token_count` — a real column, written when the provider supplies
it, nullable otherwise, and unverified against a real run here. Confirm it
before building anything on it.

## Not recorded at all

- Per-API-call latency and time-to-first-token.
- Per-tool execution duration. Measured at runtime
  (`agent/inline_tool_executors.py`) and handed to the `post_tool_call`
  hook, never written to the database.
- Failed or retried model calls. There is no API error log; the only
  traces are the compression failure counters and
  `gateway_hygiene_state.failure_streak`.
- Any split of queue wait vs model think time vs tool time.

Hermes states the first two itself, in `hermes_cli/session_export.py`:
*"Hermes persists no model/tool stopwatch samples, so message timestamps
are the durable floor."*

So the only timing substrate is `messages.timestamp`, and every duration
below run level is an **inter-message gap** conflating model thinking, tool
execution and queue wait. That is usable for comparing agents on this
harness, because the conflation is identical for all of them. It must not
be labelled model latency, and it is not comparable across harnesses.

If the real split is ever needed, the `post_tool_call` hook is where it
lives — a harness-side change, not a query.

## One row per run

Given the lineage tip's session id:

```sql
WITH RECURSIVE chain(id) AS (
  SELECT :tip
  UNION
  SELECT s.parent_session_id FROM sessions s JOIN chain c ON s.id = c.id
   WHERE s.parent_session_id IS NOT NULL
)
SELECT (SELECT MIN(started_at) FROM sessions
          WHERE id IN (SELECT id FROM chain))            AS started_at,
       (SELECT MAX(COALESCE(ended_at, started_at)) FROM sessions
          WHERE id IN (SELECT id FROM chain))            AS ended_at,
       (SELECT COUNT(*) FROM chain)                      AS segments,
       (SELECT COUNT(*) FROM messages
          WHERE session_id IN (SELECT id FROM chain))    AS messages,
       (SELECT COUNT(*) FROM messages
          WHERE session_id IN (SELECT id FROM chain)
            AND role = 'tool')                           AS tool_results,
       (SELECT COUNT(*) FROM messages
          WHERE session_id IN (SELECT id FROM chain)
            AND finish_reason = 'length')                AS truncated,
       SUM(u.api_call_count)                             AS api_calls,
       SUM(u.input_tokens)                               AS in_tok,
       SUM(u.output_tokens)                              AS out_tok,
       SUM(u.cache_read_tokens)                          AS cache_read_tok,
       SUM(u.reasoning_tokens)                           AS reason_tok,
       SUM(CASE WHEN u.task  = '' THEN u.output_tokens ELSE 0 END)
                                                         AS out_tok_main,
       SUM(CASE WHEN u.task != '' THEN u.output_tokens ELSE 0 END)
                                                         AS out_tok_aux,
       SUM(COALESCE(NULLIF(u.actual_cost_usd, 0), u.estimated_cost_usd))
                                                         AS usd
  FROM session_model_usage u
 WHERE u.session_id IN (SELECT id FROM chain);
```

Keep the `task = ''` / `task != ''` split visible in any report. It
separates what the agent spent investigating from what the runtime spent
compressing and captioning on its behalf. Two agents with the same total
can differ sharply on that ratio, and it is a property of the agent's
context discipline rather than of the case.

## Reading the database

Hermes opens `state.db` in WAL mode (`sqlite_support.py`, with DELETE
fallbacks only where shared memory and byte-range locks are unavailable).
Two consequences for a read-only consumer:

- With no live Hermes process the `-wal`/`-shm` sidecars may be absent, and
  a `mode=ro` open can fail outright: SQLite needs to create the shm to
  read the WAL.
- Forcing the open with `immutable=1` reads the main file only and silently
  skips everything still in the WAL, losing the tail of the run while
  exiting successfully. Do not do this.

Snapshot first, then read the snapshot read-only. The snapshot is also a
fixed set of bytes that can be hashed, which R9 wants anyway.

Default locations: `$HERMES_HOME/state.db`, i.e. `~/.hermes/state.db`, or
`~/.hermes/profiles/<name>/state.db` for a named profile.
