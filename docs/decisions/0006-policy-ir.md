# 0006. An internal policy representation, with the Collector as oracle

## Context

TellGap needs to evaluate a telemetry change offline, on recorded spans. Writing
a Collector for every rule would tie the tool to one collector version and make
evaluation slow and opaque.

## Decision

TellGap has a small, versioned policy representation with three record-local
kinds: `drop_spans`, `drop_attribute`, `mask_attribute`. It evaluates policies
itself. The OpenTelemetry Collector, at a pinned version, is the oracle for
whether that evaluation agrees with what the Collector would do; offline
evaluation counts only within the conformance-verified subset.

Three Collector facts shaped the semantics and are recorded here because each
was once got wrong:

- A filter processor's conditions are OR-ed.
- `error_mode: ignore` logs a condition error and continues with the next condition; it does not drop the record.
- `error_mode: propagate` returns the error up the pipeline, and the payload is dropped.
- Hashing or masking a value is relabelling, not loss, for evidence that does not read the value.

## Consequences

- Evaluation is deterministic and fast, and the same code runs on any machine.
- Agreement with the Collector is a separate claim that needs its own evidence; see `docs/limitations.md`.
- Rules must be record-local. Sampling and batching are out of scope.
