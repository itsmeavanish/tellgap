# Conformance (planned, not implemented)

TellGap evaluates its own policy representation. Whether that agrees with what
the OpenTelemetry Collector does to the same spans is a separate claim, and it
has not been tested. This file records the run that would test it, so that
nobody mistakes TellGap's own evaluation for the Collector's behaviour.

## What would be compared

For every construct in the policy representation, the same input records go
through two paths:

1. **TellGap**: `tellgap.policy.apply` on the records.
2. **The Collector**, pinned to one version, configured from the same policy.

The outputs are compared record by record: the same spans kept, the same
attributes removed, the same values masked. One difference is a failure.

| Policy construct | Collector counterpart | Cases |
| --- | --- | --- |
| `drop_spans` by `service`, `name`, `kind`, `status` | `filter` processor on `traces.span` | each field alone, lists, several fields together |
| `drop_spans` by `attributes` | `filter` processor with an attribute condition | equal value, different value, attribute absent |
| `drop_attribute` | `transform` processor, `delete_key(attributes, "k")` with a `where` clause | matching and non-matching spans |
| `drop_attribute` with a `when` | as above | the `when` reads the attribute it deletes; the `when` reads another one |
| `mask_attribute` | `transform` processor, `set(attributes["k"], "***")` with a `where` clause | as above |
| Rule order | processor order | a rule that reads an attribute an earlier rule rewrites |

## The three filter-processor error modes

Each case is also run with the filter processor's `error_mode` set to each of
its values, because they behave differently and each was got wrong once in
review:

| `error_mode` | What the Collector does when a condition errors |
| --- | --- |
| `ignore` | Logs and continues with the next condition. It does **not** drop the record |
| `silent` | Continues silently |
| `propagate` | Returns the error up the pipeline, and the payload is dropped |

TellGap's evaluation has no error mode: its conditions cannot error on a
missing field. Conformance therefore holds only for policies whose conditions
are total, and the run must say so for each case.

## How it would run

- The Collector runs from its pinned image, in the same Docker environment as
  the reference workload, with a configuration generated from the policy.
- Records are written as OTLP/JSON lines, read back the same way.
- The report is record by record, with the version and digest of the Collector
  image and of the configuration.

## Why it is not here yet

The Docker environment needed is in use by the reference-workload capture, and
a harness that has never run would be a claim without evidence. Until this run
exists, "what TellGap says" and "what the Collector does" are unverified
(`docs/limitations.md`).
