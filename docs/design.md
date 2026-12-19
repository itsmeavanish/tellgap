# TellGap design

Status: agreed in a design review and confirmed by the project owner on 2026-12-19. This document is the record of that review and is kept as agreed. The deterministic gate it describes is implemented; what is verified and what is not is listed in the README and in `docs/limitations.md`. The research track is not implemented. The conformance run against the Collector has been made (`docs/conformance.md`). One assumption in section 10 was corrected during implementation: a restoration's feasibility is not monotone (`docs/decisions/0013-restoration-not-monotone.md`). Development is quality-driven: milestones end on evidence, not on dates.

Legend: **F** verified fact · **D** decision · **A** assumption · **X** experiment

## Delegated questions

These nine decisions were taken on the owner's behalf, with the owner's agreement.

| Q | Decision | Reason |
| --- | --- | --- |
| Q30 | Compare by **set disjointness** between failure classes. Slot IDs serve only the repeatability screen and severity. | The claim is about one operation. Slot matching passes swapped cases such as {x, y} against {y, x}. |
| Q31 | Five benchmark families, a parametric generator, smoke in CI and the full set nightly. Publish measurements. | A benchmark must answer a question. |
| Q32 | W0 toy; W1 reduced OpenTelemetry Demo driven by a deterministic probe with its own flags; W2 deferred. | Independently designed, reuses the probe and capture, and fits this machine. |
| Q33 | Research target is single-operation overlap of capture-weighted marginals, estimated by pooling. G is a diagnostic. | Pooling is the estimand by definition. G holds only for exchangeable captures. |
| Q34 | Own repository, one monorepo, research code kept outside the package, one decision record per major choice. | Nothing shipped depends on research code. |
| Q35 | Rename to **TellGap**; Apache-2.0; PyPI and Action first; publish the calibration results. | The witness is the product. |
| Q36 | No AI in V1; agent evaluation is a V2 research item. | No identified user; the witness is one templated sentence. |
| Q37 | Witness-first 90-second demo; a six-minute recording adds the edge cases. | A witness needs no architecture to understand. |
| Q38 | Milestones gated on exit evidence, with a real-data slice ahead of the engine build. | The riskiest unknown is whether real captures repeat. |

On the name: `tellgap` was free on PyPI, GitHub and the Homebrew tap when this was written. Domains and trademarks were not checked.

## 1. Problem statement

Teams cut telemetry to control cost. Some cuts remove the only evidence separating two failures with the same symptom, and no application test notices.

**D** TellGap checks a proposed telemetry configuration change against a corpus of labelled, recorded failures. It reports, with a concrete witness, every pair of failure classes that becomes indistinguishable, plus the cheapest restoration.

**F** The original research question is answered exactly for deterministic recorded executions. For populations of observations the estimand is defined, and no estimator is reliable yet.

## 2. Target users and use cases

- **D** Primary user: the platform engineer who owns telemetry pipeline configuration and reviews changes.
- **D** Use cases: a pull-request check on a telemetry config change, and an audit of which known failures are already indistinguishable.
- **D** Service teams own scenarios; the platform owns capture and engine.

## 3. Product proposition

- **F** The prototype's logic is exact on the toy corpus: 10 tests and 8 reference runs pass.
- **F** The nearest tool, otelsight, gates aggregate volume, not diagnostic evidence.
- **D** The proposition: a reproducible example of a distinction your change removes, plus the cheapest fix.
- **A** Not validated: how often such cuts happen, whether teams maintain corpora, and whether distinguishable evidence leads to correct diagnosis.

## 4. Unvalidated hypotheses

Each has a test. **X** Policy matrix on the real workload (A1, A5); baseline audit (A2); sufficiency and spuriousness tests on path evidence (A3); oracle against captured operations, at least 90% (A6); coverage report (A7); blind pilot (A8); verification on separate captures (A9); calibration suite (A10); measured effort on the first integration corpus (A11).

**D** Population experiments use 5 exploratory and 20 confirmatory captures per condition.

## 5. MVP scope (v0.1.0)

- **D** A deterministic witness gate over spans: OTLP ingest, trace scope, workflow and symptom selection, representations K0, K0p, K1 and K3.
- **D** Manifest v1, and a policy representation with three record-local kinds, checked against one pinned Collector version.
- **D** Set-disjointness comparison with a repeatability screen.
- **D** Restore-to-baseline repair: exact up to 16 units, corpus-weighted cost, verified on separate captures.
- **D** JSON and Markdown reports, a CLI with exit codes 0 to 3, a GitHub Action wrapper, an audit report, and the five demonstration cases on the reduced Demo.
- **D** A benchmark report, and documentation with a limitations page.

## 6. Explicit non-goals in V1

- **D** Sampling, and transforms that add or rewrite.
- **D** Source-code instrumentation analysis, free-text log mining, and metrics.
- **D** Hosted service, dashboard, comment bot, automatic commits, and vendor billing claims.
- **D** AI in the decision path, and distributional blocking decisions.
- **D** Evaluating redaction changes: the capture-time scrub is fixed.
- **D** A whole-execution estimand, and production incident ingestion.

## 7. System architecture

- **D** One Python package with a library core and a CLI. No services and no database server.
- **D** Modules: `corpus`, `ingest`, `observe`, `policy`, `compare`, `repair`, `report`.
- **D** Flow: captures → observe → policy views → compare → repair → report.
- **D** `compare` and `repair` are pure functions of observation tables and policy views. `policy` is the only impure module.

## 8. Mathematical foundations

**Deterministic.**

- **D** For classes A and B and a view π, the classes are distinct when {π(o) : o ∈ A} and {π(o) : o ∈ B} share nothing. A regression is distinct at baseline and not distinct under the candidate. This is the prototype's distance at loss 0.

**Repair.**

- **D** Minimise cost(X) over restored units X so that every regressed pair is distinct again. Restoring refines the evidence, so feasible sets are upward-closed and cost-ordered search stops at the first feasible set.
- **F** With one observation per class this is a minimum hitting set, the minimum-reduct problem. The hitting-set form is confirmed by Yao & Zhao (2009); NP-hardness rests on a secondary source only.
- **D** Costs are non-additive across overlapping rules, so cost(X) is measured as the volume difference of the complete edit.

**Distributional (research only).**

- **D** The estimand is O = Σ min(P̄_A, P̄_B), the overlap of capture-weighted marginals.
- **F** The equal-prior single-observation Bayes error is O/2 (Tsybakov 2009, §2.4).
- **F** The gap statistic G = S − X satisfies G = (1 − O) − (1 − S) + (O − X) exactly, so G estimates single-operation separability only when within-class capture differences are exchangeable sampling noise.
- **D** δ = 0.10 on the true-overlap scale.

## 9. Technology stack

- **D** Python with a lockfile, NumPy, SciPy, pytest, Hypothesis. Polars and PyArrow when the data path needs them.
- **D** JSONL for captures and Parquet for derived tables. Docker under WSL only for the pinned Collector. GitHub Actions.
- **D** Not justified: Go, Rust, TypeScript, PostgreSQL, ClickHouse, Redis, Kafka, Temporal.
- **F** On the development machine Python 3.14.2 is the working interpreter and the launcher's 3.12 entry points at a missing install.

## 10. Core algorithms

- **D** Ingest and trace grouping; selection predicate on the unfiltered capture; key extraction.
- **D** Record-local policy evaluation: drop, delete attribute, mask or bucket.
- **D** Hash-based support intersection with canonical verification of matches; witness extraction; collision fraction; repeatability screen over k executions.
- **D** Cost-ordered repair search with a greedy incumbent. Results are labelled optimal, feasible, search-inconclusive or unsupported.
- **D** Differential conformance against the pinned Collector.
- **D** Research only: pooled overlap, self-overlap, gap statistic, heterogeneity screen, capture-level bootstrap, Holm.

## 11. Input and output contracts

- **D** Inputs: a corpus (one directory per capture), an analysis configuration, a baseline policy and a candidate policy.
- **D** Outputs: a JSON result (verdicts, witnesses, repair, coverage, digests, limitations) and a Markdown summary.
- **D** Exit codes: 0 no regression on corpus, 1 regression found, 2 input error, 3 insufficient evidence. Precedence is 2, 1, 3, 0.

## 12. Data model

- **D** Manifest v1 records capture facts only: identity, workflow, provenance digests, ground truth with an oracle and counts, capture window and digest, quality counts, sensitivity class, scrub-policy version.
- **D** The analysis configuration records interpretation: scope, selection, representation, mode.
- **D** The observation table carries corpus, capture, scenario, class, role, observation and slot IDs, and feature keys.
- **D** Labels and identity fields never enter features.

## 13. CLI

- **D** `tellgap check CORPUS --base P --candidate Q`, with analysis, cost-mode and search-limit options.
- **D** `tellgap audit`, `tellgap validate`, `tellgap conformance`.
- **D** The existing `tracegap.py` stays as the reference mode. `--loss` lives only there.

## 14. Telemetry processing

- **D** Spans are the V1 signal. Logs wait for real event names. No metrics.
- **D** Capture once, analyse offline.
- **D** Observation membership is frozen from the unfiltered capture and the oracle. The policy is applied to raw records, then features are extracted inside the frozen boundaries.
- **D** Verified empty observations are kept. Real replay happens only outside the verified subset.

## 15. Integration

- **D** The Action resolves the base to an exact SHA and verifies corpus digests. One wrapper records the original exit code and applies enforcement: 1 and 2 fail, 3 warns by default and fails in strict mode.
- **D** It runs on every relevant pull-request event, with read-only permissions and pinned actions.
- **D** The acknowledgement label ships only if approver identity can be enforced read-only.
- **D** otelsight is evaluated as a replay backend; otherwise the pinned Collector runs directly.

## 16. Testing

- **D** Property tests against brute force, golden tests on toy fixtures, and schema tests.
- **D** Conformance record by record, including the three filter-processor error modes.
- **D** Byte-identical outputs on repeated runs.
- **D** The five acceptance cases on the real workload, and dogfooding on the project's own repository.
- **D** A pre-registered calibration suite for research.

## 17. Benchmark methodology

- **D** Families: correctness, conformance, repeatability, performance and calibration.
- **D** Inputs: a parametric generator (captures, operations, cells, sparsity, overlap, heterogeneity) plus real corpora.
- **D** Reports carry hardware, versions, digests, sizes, median and spread over at least 5 runs, and peak memory.
- **A** Hypotheses to measure on the development laptop: under 60 s for an M0-scale corpus, under 2 min for 2,000 replicates, under 60 s for 16-unit enumeration.

## 18. Security and privacy

- **D** Corpora are confidential by default and need a sensitivity classification to publish.
- **D** Reports show normalised keys, statuses, counts and report-local witness IDs. Raw identifiers and attribute values are excluded.
- **D** Names are hidden by default for public repositories and confidential corpora.
- **D** Artifacts are sanitised with a 90-day ceiling. Confidential fixtures never run in untrusted pull-request execution.

## 19. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Demo captures do not repeat | Repeatability screen first; second workload as fallback |
| Statistical gate never qualifies | It is research; the product does not depend on it |
| Corpus covers little | Exit 3 with remediation hints |
| Collector semantics drift | Pinned image and conformance suite |
| Cost misestimated under overlapping rules | Measure the complete edit |
| Privacy leak in reports | Deny by default; synthetic public fixtures |
| Repair overfits the corpus | Verify on separate captures |
| Service teams never supply scenarios | Piggyback on integration tests; measure effort |
| Scope creep | Milestones gated on evidence |

## 20. Decision records to write

1. Gate first, audit alongside, distributional as research.
2. Test framing: a fail is a witness; a pass covers only the corpus.
3. Spans as primary evidence.
4. Set disjointness as the contract.
5. Capture manifest separate from analysis configuration.
6. Internal policy representation with the Collector as oracle.
7. Pooled marginal as the research estimand; G as a diagnostic.
8. Insufficient evidence is a first-class outcome.
9. Restore-to-baseline repair with measured cost and separate verification.
10. One Python package, files only.
11. No AI in V1.
12. Apache-2.0 and the rename.

## 21. Milestones

No dates. Each milestone ends on evidence.

| Milestone | Exit evidence |
| --- | --- |
| A. Own repository; prototype kept as reference mode | CI green; brute-force cross-check; byte-identical outputs |
| D0. Real-data slice | Results file and note; repeatability verdict per scenario |
| B. Ingest, observation model, manifest v1 | Schema tests; toy and hand-built fixtures |
| C. Policy layer and conformance | Record-by-record report for every V1 construct |
| D. Reference harness hardened | Completeness ≥ 90% and a repeatability verdict for every scenario |
| E. Deterministic gate end to end | The five demonstration cases on the real workload |
| F. Action, wrapper, acknowledgement, dogfooding | Failing, harmless and insufficient pull requests reproduced on the project's repository |
| G. Release evidence | Benchmarks, docs, limitations, demo recording, v0.1.0 |

Research runs independently: estimand and calibration suite (R1), observation-model comparison on Demo captures (R2), audit report (R3), blind pilot after E (R4).

## 22. Acceptance criteria for v0.1.0

- **D** The five cases pass on the real workload: failing change, harmless change, repair, existing ambiguity, unstable case (exit 3).
- **D** Every gated scenario repeats identically over 5 executions in both views.
- **D** Capture completeness is at least 90% against the oracle.
- **D** Conformance passes for every V1 construct.
- **D** Exit-code contract tests pass, including precedence.
- **D** Repeated runs give identical output digests.
- **D** The benchmark report is published with measured figures.
- **D** The blind pilot and distributional blocking are not required.

## 23. Repository structure

```
tellgap/
  src/tellgap/     corpus, ingest, observe, policy, compare, repair, report, cli
  tests/  fixtures/
  conformance/     benchmark/  demos/  action/
  experiments/     research code and pre-registered specs (not in the package)
  reference/       the original prototype, as the reference mode
  docs/            design; later contracts, limitations and decision records
  .github/workflows/
```

Directories appear as their milestone starts.

## 24. Demonstration

- **D** 90 seconds: one failed operation with two causes; a pull request with a real Collector edit; the failing check with its witness; the one-line repair and the passing re-run; one sentence of scope.
- **D** Six-minute recording: a harmless change, an existing ambiguity, an unstable case, the acknowledgement flow, and why the gate is deterministic first.
- **D** The closing line: a pass means no collision on this corpus; a fail is a reproducible witness.

## 25. First implementation issues

- **D** Issue 0: make the project folder its own local Git repository, keeping the prototype as the reference mode, with licence and skeleton.
- **D** Issue 1, the real-data slice: bring up the reduced Demo in WSL Docker with a pinned image. Write a deterministic checkout probe. Capture five executions each of healthy, `paymentFailure` at 100% and `paymentUnreachable`. Write manifests. Compute K1 vectors per checkout trace, then report completeness, repeatability, and set disjointness for the payment pair and both healthy-versus-fault pairs, at baseline and under one offline policy that drops payment-service spans.
- **X** Exit evidence: a results file and a one-page note. If the repeatability screen fails, the reference workload is revisited before B and C.

## Background reading found during the review

- otelsight (github.com/otelsight/otelsight): replays recorded OTLP through two Collector configs in CI; gates aggregate volume.
- Thapa, "Telling Failures Apart" (Zenodo, November 2026): pairwise distinguishability of injected failures under application-code changes.
- Borges & Werner, "Continuous Observability Assurance in Cloud-Native Applications" (ICSA 2025 poster).
- Microsoft OpenRCA and DSTBench: labelled fault corpora built on the OpenTelemetry Demo.
- Sampath et al., "Diagnosability of discrete-event systems" (IEEE TAC, 1995).
- Yao & Zhao, "Discernibility matrix simplification for constructing attribute reducts" (Information Sciences, 2009).
- Tsybakov, "Introduction to Nonparametric Estimation" (Springer, 2009), §2.4.
- Andrews, "Inconsistency of the bootstrap when a parameter is on the boundary of the parameter space" (Econometrica, 2000).
