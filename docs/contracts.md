# Contracts (v0.1.0)

What TellGap reads, what it writes, and what each outcome means. If the code and
this page disagree, the tests in `tests/` decide; please open an issue.

## Inputs

A run takes three or four inputs:

| Input | Where it comes from | Who owns it |
| --- | --- | --- |
| **Corpus** | Labelled, recorded failures | The team that can inject faults |
| **Baseline policy** | The base commit of the pull request | The pull request's target branch |
| **Candidate policy** | The pull request head | The author of the change |
| **Analysis configuration** | Next to the corpus, or given explicitly | Whoever defines what counts as evidence |

The corpus records facts. The analysis records choices. They are never mixed: the
same corpus can be analysed under a different representation without editing it.

### Corpus

```
corpus/
  corpus.json                  index: {"corpus_id": "...", "captures": ["<dir>", ...]}
  analysis.json                optional; the analysis configuration
  <scenario>/<capture>/
    manifest.json              what was captured and how it was verified
    spans.json                 OTLP/JSON traces: one export, a list of exports, or .jsonl
```

Without `corpus.json`, every `<scenario>/<capture>/manifest.json` two levels
down is a capture. A `manifest.yaml` works when PyYAML is installed.

#### Manifest v1

| Field | Required | Meaning |
| --- | --- | --- |
| `schema_version` | yes | `"1.0"` |
| `identity.corpus_id` | yes | Same for every capture |
| `identity.capture_id` | yes | Unique in the corpus |
| `identity.scenario_id` | yes | The workload and fault that produced this capture |
| `identity.failure_class` | yes | What TellGap compares; several scenarios may share one |
| `identity.role` | yes | `healthy` or `fault` |
| `workflow.name` | yes | The workflow the operations belong to |
| `workflow.symptom` | yes | What an operator would see. Same-symptom fault pairs are the discriminating ones |
| `provenance.source` | yes | `synthetic`, `integration_test`, `controlled_experiment` or `incident_export` |
| `provenance.*` | no | `application_version`, `collector_version`, `collector_config_digest`, `fault_configuration_digest`, `workload_digest`, `probe_version` |
| `ground_truth.verified_by` | yes | How the label was established. TellGap records it and never reads it |
| `ground_truth.root_cause_component`, `affected_dependency` | no | For evaluation |
| `ground_truth.outcomes` | yes | `attempted`, `succeeded`, `failed`; succeeded + failed ≤ attempted |
| `capture.format` | yes | `otlp_json` |
| `capture.path` | yes | Relative to the capture directory |
| `capture.sha256` | no | Digest of the telemetry file. A mismatch is an input error |
| `capture.window` | no | `start` and `end` of the capture |
| `quality.expected_operations` | yes | Operations the probe intended |
| `quality.aligned_operations` | yes | Operations found in the capture |
| `quality.capture_complete` | yes | False marks the capture incomplete: a fact, not an error |
| `sensitivity.classification` | yes | `synthetic`, `public` or `confidential` |

Unknown fields are errors. A span with a missing or all-zero trace or span id is
an input error: OTLP prints an all-zero id as absent, and it identifies nothing.
An all-zero parent id means a root. One failure class cannot mix roles or
symptoms across its scenarios. A digest mismatch, an unreadable file or a malformed manifest is
exit 2 before anything is compared.

### Analysis configuration

```json
{
  "scope": "trace",
  "selection": {
    "type": "workflow",
    "workflow": [{"root_name": ["checkout"]}],
    "slot_attribute": "tellgap.slot"
  },
  "representation": "K1",
  "required_repeats": 1
}
```

| Field | Default | Meaning |
| --- | --- | --- |
| `scope` | `trace` | What one observation is. Only `trace` exists |
| `selection.type` | `workflow` | `workflow`: every trace of the workflow. `symptom`: additionally those showing the symptom |
| `selection.workflow`, `selection.symptom` | empty | Lists of conditions, all of which must hold |
| `selection.slot_attribute` | none | An attribute that names an operation across executions. Used for the repeatability screen and display only, never to match evidence |
| `representation` | `K1` | Which keys count as evidence |
| `required_repeats` | `1` | Executions whose evidence multisets must agree before a scenario counts |

Conditions: `root_name` and `root_status` look at the roots of the trace (spans
whose parent is absent); `contains` matches any span by `service`, `name`,
`kind`, `attributes`; `contains_status` adds a `status`. Selection is always
evaluated on the **unfiltered** capture, never on what a policy left behind.

| Representation | Evidence of one observation |
| --- | --- |
| `K0` | Counts of `service/name` |
| `K0p` | Presence of `service/name` |
| `K1` | Counts of `service/name[status]` |
| `K3` | Counts of `parent -> child` edges; `ROOT` for a root, `?/?` for a missing parent |

Identity and timing fields never become evidence.

### Policy

```json
{
  "schema_version": "1.0",
  "rules": [
    {"id": "drop-provider-call", "kind": "drop_spans", "when": {"service": ["payment"], "name": ["provider-call"]}},
    {"id": "mask-token", "kind": "mask_attribute", "when": {"name": ["charge"]}, "attribute": "token", "replacement": "***"},
    {"id": "drop-secret", "kind": "drop_attribute", "when": {"service": ["payment"]}, "attribute": "secret"}
  ]
}
```

- Rules apply **in order**, and each is **record-local**: an output span depends
  on its input span alone.
- `when` matches on `service`, `name`, `kind`, `status` (a value or a list, any
  of which matches) and on `attributes` (all must be equal).
- An attribute condition compares the value's rendered text. A value that was
  not a string in the record matches too, where a Collector condition with a
  string literal would not. The result carries a `conformance` note whenever
  that happens.
- Unknown fields and unknown kinds are errors.
- A rule's identity is its meaning (kind, `when`, `attribute`, `replacement`),
  not its `id`. Renaming a rule changes nothing; reordering can.
- Out of scope in V1: sampling, batching, and anything that adds or rewrites spans.

## Comparison

A failure class is **apart** from another under a policy when no observation of
one carries the same evidence as any observation of the other.

| Verdict | Baseline | Candidate | Meaning |
| --- | --- | --- | --- |
| `regression` | apart | collides | The change made two recorded failures impossible to tell apart |
| `unaffected` | apart | apart | Nothing lost |
| `resolved` | collides | apart | The change separates a pair the baseline could not |
| `persistent` | collides | collides | The corpus itself cannot tell these apart, before and after |
| `unevaluable` | | | The repeatability screen failed for a scenario of this pair in at least one view |

| Comparison | Between | Blocks? |
| --- | --- | --- |
| `detection` | A healthy class and a fault class | Yes |
| `discrimination` | Two fault classes with the same symptom | Yes |
| `informational` | Two fault classes with different symptoms | Never |

### Screen

A scenario is screened under each policy separately. It is insufficient when:

| Reason | Condition |
| --- | --- |
| `no_observations` | No trace is selected |
| `under_repeated` | Fewer captures than `required_repeats` |
| `unstable` | Executions produce different evidence multisets |
| `incomplete` | A capture is marked `capture_complete: false` |

### Witness

Every colliding pair under the candidate lists up to six witnesses, shortest
evidence first. A witness names one observation from each class that now carry
the same evidence, shows that evidence, and shows what each side alone had at
baseline. Trace ids and slots are included only with `--reveal-identity`.
`collision_fraction` is the share of each class's observations that now look
like the other class.

### Restoration

A **unit** is a candidate rule whose meaning is not in the baseline. Giving a
set of units back yields the policy `candidate − units`. A set is **feasible**
when no blocking comparison regresses, and no pair the candidate could evaluate
becomes impossible to evaluate.

Feasibility is **not monotone**: giving back a rule returns spans to both
classes at once and can re-create a collision (see `docs/decisions/0013`).
The search therefore enumerates subsets itself, smallest first, and prunes only
what it can prove:

- supersets of a feasible set, when no rule reads an attribute another rule rewrites;
- subsets already costing more than the best found, under the same condition.

| Label | Meaning |
| --- | --- |
| `optimal` | Every subset was considered or validly ruled out; no cheaper restoration exists |
| `feasible` | A restoration was found before every subset could be considered; a cheaper one may exist |
| `bounded_approximation` | More units than `--max-units`: units added cheapest first, then taken back while the pairs stay apart; the stated bounds hold |
| `no_supported_repair` | No subset restores the pairs; the cause is outside the units TellGap can give back (a baseline rule moved or removed) |
| `search_inconclusive` | The search stopped and found nothing |

| Cost mode | Cost of a restoration |
| --- | --- |
| `uniform` | Number of rules given back |
| `volume` | Values the candidate took away that come back: one per span dropped, attribute removed, attribute masked. Not additive across rules that drop the same spans |

A suggested restoration never clears the check on its own. Apply it and run
again; `--verify-with CORPUS` runs the restored policy on a separate capture set.

## Exit codes

| Code | Name | Condition |
| --- | --- | --- |
| `0` | `no_regression_on_corpus` | No blocking comparison regresses, every one was evaluable, at least one was apart at baseline |
| `1` | `regression_found` | At least one blocking comparison regresses |
| `2` | `input_error` | Unreadable or inconsistent corpus, policy or analysis |
| `3` | `insufficient_evidence` | Nothing regresses, but a blocking comparison was unevaluable, none was apart at baseline, or nothing is blocking |

Precedence is 2, then 1, then 3, then 0: a witness is reported even when another
pair cannot be evaluated; missing evidence never hides a demonstrated collision.

Enforcement (`tellgap enforce`) turns a code into a job result: 0 passes, 1 and 2
fail, 3 warns by default and fails with `--on-insufficient fail`.

## Output

`tellgap check` writes the same result three ways: text to the terminal, JSON
with `--json`, Markdown with `--markdown`, and the Markdown appended to
`--summary` (for `$GITHUB_STEP_SUMMARY`). Repeated runs are byte-identical.

| JSON key | Content |
| --- | --- |
| `tellgap_version`, `mode` | What produced the result |
| `exit_code`, `exit_name` | The verdict |
| `corpus` | Id, sensitivity, capture ids, digest per capture |
| `analysis` | The configuration that was applied |
| `policies` | Rule count and digest of each policy; `change.added`, `change.removed`, `change.baseline_rules_intact` |
| `coverage` | Scenarios, classes, captures, observations per scenario, comparisons and how many block, regress, persist or are unevaluable |
| `screen` | Per view and scenario: status, captures, observations per capture, distinct evidence multisets, reasons |
| `comparisons[]` | One per pair: classes, type, blocking, verdict, apart flags, witnesses, collision fraction, separating vectors |
| `repair` | Label and its meaning, units with single cost, restored rules, cost, alternatives, search statistics, `baseline_rules_intact`, `restoring_all_units` |
| `verification` | With `--verify-with`: the separate corpus, its digests, both exit codes, a summary |
| `conformance` | Only when a rule's attribute condition touches a value that was not a string: the rules, the attributes, how many spans, and what it means |

With `--redact`, every evidence key becomes `key-N` in order of first appearance
and `redacted: true` is set. Verdicts do not change.
