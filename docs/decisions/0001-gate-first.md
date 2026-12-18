# 0001. Gate first, audit alongside, distributional analysis as research

## Context

Two products were on the table. A statistical one estimates how much
distinguishability a telemetry change loses on a distribution of operations. A
deterministic one replays labelled, recorded failures and reports an exact
collision. The statistical estimators under consideration failed stress cases in
review: a ratio estimator moved by 0.134 on a null case, and a gap statistic
proved to describe a different quantity than the one-operation question.

## Decision

The pull-request gate is deterministic. It replays a corpus of recorded failures
under the baseline and candidate policies and reports any pair of failure classes
that becomes impossible to tell apart, with a witness. The audit command reports
the same for a single policy. Distributional analysis continues as an
independent research track and is not on the decision path.

## Consequences

- A fail is exact and reproducible; a pass is limited to the corpus.
- The product is useful before any statistical method qualifies.
- Research results can be negative without affecting the gate.
