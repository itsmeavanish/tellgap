# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[SemVer](https://semver.org/). Milestones end on evidence, not on dates, so
entries say what became true rather than when it was due.

## [0.1.0] - 2026-12-19

### Added

- `tellgap check`: compares a candidate telemetry policy against a baseline over
  a labelled corpus and reports, with a witness, every pair of failure classes
  that becomes impossible to tell apart.
- `tellgap audit`: lists every pair of failure classes one policy cannot tell apart.
- `tellgap validate`: loads a corpus and reports what it contains.
- `tellgap demo`: writes a small example and fails it on purpose.
- `tellgap enforce`: maps a TellGap exit code to a job result for CI wrappers.
- Exit-code contract: 0 no regression on the corpus, 1 regression found,
  2 input error, 3 insufficient evidence, with precedence 2, 1, 3, 0.
- Repeatability and completeness screen per scenario and view, with reasons:
  `no_observations`, `under_repeated`, `unstable`, `incomplete`.
- Restoration search: the cheapest candidate rules to give back, with labels
  `optimal`, `feasible`, `bounded_approximation`, `no_supported_repair`,
  `search_inconclusive`; costs uniform or measured as volume; optional
  verification on a separate capture set.
- Corpus manifest v1 with digests, an analysis configuration separate from it,
  and a policy representation of three record-local rule kinds.
- Reports as text, JSON and Markdown, byte-identical across runs, with optional
  redaction of evidence keys.
- A GitHub Action with base-commit resolution, read-only permissions, pinned
  third-party actions, step summary, artifact and enforcement.
- A teleprompter for the ninety-second demonstration (`demo/ninety_seconds.py`),
  which runs each beat and says what to narrate.
- A committed toy corpus with seven example policies; a benchmark script with
  measured figures; thirteen decision records.

### Corrected during implementation

- The restoration search no longer assumes that giving back more rules keeps a
  repaired pair apart. That is false for count-based evidence; see
  [ADR 0013](docs/decisions/0013-restoration-not-monotone.md).
- A Windows-style absolute path in a manifest's `capture.path` passed
  validation on Linux. Found by the first CI run on GitHub; both path flavours
  are now checked on every platform.
- The action checked the base commit out into the runner's temp directory,
  which `actions/checkout` refuses. Found by the action's first run on GitHub;
  it now uses `.tellgap-base/` inside the workspace.
- The toy generator produced one trace with an all-zero trace id, which OTLP
  prints as absent; the Collector emitted its spans with no trace id and
  TellGap's reader accepted them. Found by the conformance run. The reader now
  rejects an all-zero trace or span id and treats an all-zero parent as a root.
- Attribute conditions match rendered text, so on a value that was not a string
  TellGap reports a drop the Collector does not make. Also found by the
  conformance run. The result now carries a `conformance` note whenever a rule
  touches such a value.

- Conformance run against the pinned Collector (`conformance/`, `docs/conformance.md`):
  the same records through TellGap and through `opentelemetry-collector-contrib`
  0.167.0, compared record by record. 21 of 21 runs agree, 87,339 records,
  including 28,733 recorded Demo spans. It runs in CI.

### Exercised

- The action ran on GitHub on [pull request #1](https://github.com/itsmeavanish/tellgap/pull/1):
  a breaking telemetry change failed the job with a witness; the suggested
  restoration passed it.
- After the repository became public, the action ran again on
  [pull request #2](https://github.com/itsmeavanish/tellgap/pull/2) with no
  policy change: it passed, and the report it uploaded has every evidence key
  redacted.
- The acceptance cases ran on real OpenTelemetry Demo spans
  ([docs/real-data-slice.md](docs/real-data-slice.md)): 300 of 300 checkouts
  captured, five identical executions per scenario in steady state, a harmless
  change passing, a breaking change failing with a witness and the cheapest
  repair suggested, an unstable corpus exiting 3. The capture files are not in
  the repository; the reports are.

### Not yet

- The research track.
- A typed comparison for attribute values, which would close the one known gap
  in conformance.
- The demonstration recording.
