# 0007. Pooled marginal as the research estimand; G as a diagnostic

## Context

Three quantities were easy to confuse in review: the overlap of averaged capture
distributions, the average overlap between capture pairs, and the
distinguishability of a single operation (as against a whole execution). Early
estimators mixed them.

## Decision

The research estimand is single-operation overlap of capture-weighted marginals,
`O = sum over cells of min(P_A, P_B)`. With equal priors and one observation,
the Bayes error is `O/2`. The identity `G = (1 - O) - (1 - S) + (O - X)` holds
exactly, where `S` is self-overlap and `X` the cross term, but `G` describes
single-operation distinguishability only when within-class capture differences
are exchangeable sampling noise. A heterogeneity screen compares observed
self-overlap with its expectation under exchangeability. The earlier ratio
`R = O / S` is withdrawn: it fails when shared and private sparsity differ.

## Consequences

- `G` is reported as a diagnostic with its precondition, never as the gate.
- A pooled plug-in estimate is biased on a null case by an amount that decays with the square root of the sample size; calibration must account for it.
- None of this is on the V1 decision path (ADR 0001), and none of it is implemented in v0.1.0.
