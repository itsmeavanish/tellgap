# 0003. Spans are the primary evidence

## Context

Telemetry has three signals. Logs carry the richest failure descriptions but
their event names vary freely; metrics are aggregates that rarely separate two
causes of one symptom.

## Decision

V1 compares traces. A trace is one observation, and its spans supply the
evidence keys. Logs wait until real event names are available; metrics are out.

## Consequences

- Selection and scope are well defined: the trace.
- Evidence is structural (which spans, which statuses, which parent-child edges), so it is stable across executions where attribute values are not.
- Failures visible only in log text are invisible to V1.
