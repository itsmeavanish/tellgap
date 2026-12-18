# 0010. One Python package, files only

## Context

The tool runs in CI on recorded files. A database, a queue or a streaming
platform would add operations without adding a capability.

## Decision

TellGap is one Python package with no runtime dependencies. Corpora are
directories of JSON files; results are JSON and Markdown. PyYAML is optional.
NumPy and SciPy belong to the research track only.

## Consequences

- `pip install` is the whole setup; the same code runs in CI and on a laptop.
- Nothing to operate, nothing to keep running.
- Considered and not justified: Go, Rust, TypeScript, PostgreSQL, ClickHouse, Redis, Kafka, Temporal.
