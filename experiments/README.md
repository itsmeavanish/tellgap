# Experiments (research track)

Two things live here, neither of them part of the package.

- `real-data-slice/` built the corpora for, and ran TellGap on, the OpenTelemetry
  Demo capture set. Its output is `docs/real-data-slice.md`. It is evidence, not a
  dependency: nothing in `src/tellgap` imports it.
- The research track below. The distributional analysis is research. Nothing in
  the pull-request gate depends on it (ADR 0001), and none of it is implemented in
  v0.1.0. What follows records what would be measured and how, so that a later
  implementation is held to a pre-registration rather than to whatever it finds.

## Question

When a telemetry change removes evidence, how much single-operation
distinguishability between two failure classes does it remove, on a
distribution of operations rather than on a recorded corpus?

## Estimand

- Capture-weighted marginals `P_A`, `P_B` over evidence cells for classes A and B.
- Overlap `O = sum over cells of min(P_A, P_B)`.
- With equal priors and one observation, the Bayes error of telling A from B is `O / 2`.
- Loss is reported on the true-overlap scale; the smallest loss of interest is 0.10.

Three quantities that must not be confused:

1. Overlap of averaged capture distributions (`O`): the estimand.
2. Average overlap between capture pairs: a different number when captures vary.
3. Single-operation distinguishability, against whole-execution distinguishability: the gate works at the level of whole traces, this estimand at the level of one observation.

## Diagnostics, not decisions

- `G = (1 - O) - (1 - S) + (O - X)`, with `S` the self-overlap and `X` the cross term. Exact as an identity. It describes single-operation distinguishability only when within-class capture differences are exchangeable sampling noise.
- Heterogeneity screen: observed self-overlap against its Poisson expectation under exchangeability. When it fails, `G` is not reported as distinguishability.
- Withdrawn: `R = O / S`. It fails when shared and private sparsity differ.

## Calibration targets

| Target | Value |
| --- | --- |
| Family-wise error rate under the null | at most 5% |
| Coverage of interval estimates | 93% to 97% |
| Power at a loss of 0.20 | at least 80% |
| Abstention | at most 20% |
| Multiplicity | Holm, per blocking comparison |
| Captures | 5 exploratory, 20 confirmatory |

Known bias to account for: the pooled plug-in estimate is biased on a null case
by an amount that decays with the square root of the sample size. Measured in
review: 0.149 at 1,000 operations, 0.114 at 2,000, 0.083 at 4,000, 0.060 at
8,000, 0.042 at 16,000, 0.030 at 32,000, 0.021 at 64,000, 0.015 at 128,000.

## Rules

- No statistic in this track becomes a gate without the calibration above being met on a held-out set.
- `--loss` exists only in the reference mode (`reference/tracegap.py`), never in `tellgap check`.
- A negative result here is recorded and changes nothing in the gate.
