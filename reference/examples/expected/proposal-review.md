## TraceGap · Review logging policy

Compared 66 pairs. The filter introduces ambiguity in 2. The full logs already left 1 unresolved. Allowed record loss per run is 0.

### `queue_redelivery/run.jsonl` vs `send_retried/run.jsonl`

A possible shared observation is `api/accepted` × 1, `db/outbox` × 1, `inbox/delivered` × 2, `mail/attempt` × 2, `relay/published` × 1.

The filter removes these differences.

- `queue/lease` appears 2 vs 1 times.
- `worker/started` appears 2 vs 1 times.

### `queue_stalled/run.jsonl` vs `render_failed/run.jsonl`

A possible shared observation is `api/accepted` × 1, `db/outbox` × 1, `inbox/delivered` × 0, `mail/attempt` × 0, `relay/published` × 1.

The filter removes these differences.

- `queue/lease` appears 0 vs 1 times.
- `worker/started` appears 0 vs 1 times.

### Suggested change

Retain `queue/lease` to restore the baseline distinctions at a cost of 480 extra log record bytes across these runs.

Scope is limited to event counts in the supplied runs. Byte totals exclude export envelopes.
