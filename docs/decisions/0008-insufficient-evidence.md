# 0008. Insufficient evidence is a first-class outcome

## Context

A comparison can fail to evaluate: executions do not repeat, a capture is
incomplete, a scenario has no observations. Treating that as a pass would be
false reassurance; treating it as a failure would block changes for reasons
unrelated to them.

## Decision

Exit 3, `insufficient_evidence`, when a blocking comparison cannot be evaluated,
when no blocking comparison was apart at baseline, or when nothing is blocking.
Precedence is 2, then 1, then 3, then 0, so a demonstrated collision is reported
even if another pair cannot be evaluated. A wrapper decides whether exit 3
warns or fails; it warns by default.

## Consequences

- Every result carries a screen with the reason per scenario: `no_observations`, `under_repeated`, `unstable` or `incomplete`.
- Corpora that do not repeat are told so, with the scenario named.
- Strict mode exists for teams that have earned a repeatable corpus.
