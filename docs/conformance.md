# Conformance with the Collector

TellGap evaluates its own representation of a telemetry change. The question this
run answers is whether the OpenTelemetry Collector, given the same records and a
configuration translated from the same policy, produces the same output record
by record. Raw report: [`conformance/report.md`](conformance/report.md),
[`conformance/report.json`](conformance/report.json).

## Result

**Every case in the verified subset agrees: 21 of 21 runs, 87,339 records
compared, no difference in which spans survive and none in their attributes.**

| | |
| --- | --- |
| Collector | `ghcr.io/open-telemetry/opentelemetry-collector-releases/opentelemetry-collector-contrib:0.167.0`, the image the Demo capture also ran |
| Image id | `sha256:f563e1c93442c64c14b6922c9ec92ef611b74af509987e17014e685d64f2b8d0` |
| Run | 2026-12-19 13:21 UTC, on this machine, Docker inside WSL |
| Records | Generated toy records (63 spans a case) and 28,733 recorded OpenTelemetry Demo spans |
| Pipeline | OTLP receiver, `batch`, the translated processors, one OTLP/JSON exporter to a local sink |

| Group | Cases | Agreement |
| --- | --- | --- |
| `drop_spans` by `service`, `name`, a list of names, `kind`, `status`, several fields together, an attribute present on every matching span, an attribute only some spans have, no condition at all | 9 | all agree |
| The same several-field rule under `error_mode: ignore`, `silent` and `propagate` | 3 runs | all agree, and identical to each other |
| `drop_attribute`, including a rule whose condition reads the attribute it deletes | 2 | all agree |
| `mask_attribute`, including on an attribute the span does not have | 2 | all agree |
| Rule order: a mask that a later drop rule reads, and the two rules reversed | 2 | all agree, and different from each other, as order requires |
| Identity pipeline (no rules) | 1 | agrees: the Collector changed nothing |
| The three real-data policies on the recorded Demo spans: no rules, drop `payment`, drop `payment` and `frontend` and `frontend-proxy` | 3 | all agree |

The toy-record half of this run is a CI job. It passed on GitHub's own runner on
2026-12-19, with the same probes showing the same behaviour.

## The translation

`conformance/translate.py` writes one Collector processor per rule, in order:

| TellGap rule | Collector processor |
| --- | --- |
| `drop_spans` with `when` | `filter` on `traces.span` |
| `drop_attribute` | `transform`: `delete_key(attributes, "k")` with a `where` clause |
| `mask_attribute` | `transform`: `set(attributes["k"], "***")` with a `where` clause` |

A `when` becomes OTTL: `resource.attributes["service.name"] == "payment"`,
`name == "provider-call"`, `kind == SPAN_KIND_CLIENT`,
`status.code == STATUS_CODE_ERROR`, `attributes["k"] == "v"`, joined with `and`.
A list of values becomes one condition per value: this Collector's condition
language has no membership test (the first translation attempt used
`in [...]` and the Collector refused the configuration). The filter processor
ORs its conditions, and a transform statement repeated per condition is
equivalent.

An example, for a rule that drops errored client calls to the payment provider:

```yaml
filter/r0:
  error_mode: ignore
  traces:
    span:
      - 'resource.attributes["service.name"] == "payment" and name == "provider-call" and kind == SPAN_KIND_CLIENT and status.code == STATUS_CODE_ERROR'
```

## What the probes showed

Two probes sit outside the verified subset. They record how the two differ.

**A non-string attribute value.** The record carries `attempt` as an integer
`1`; the policy drops spans with `attributes: {attempt: "1"}`. TellGap matches
(the rendered value is `1`) and drops the span. The Collector keeps it, under
all three error modes, and logs nothing: a type mismatch is simply false.
TellGap matches attribute values by their rendered text; the Collector compares
typed values. For such an attribute TellGap can report a drop the Collector does
not make, which adds a collision and never hides one. TellGap now says so in the
result (`conformance` in the JSON, a note in the text and Markdown reports)
whenever a rule's attribute condition touches a value that was not a string.

**A condition that errors.** No TellGap policy can produce one, so this is a
Collector-only probe: `attributes["flag"][0] == "1"` on a boolean. Observed on
this version:

| `error_mode` | Record | Log |
| --- | --- | --- |
| `ignore` | kept | one line at **warn** level: `failed to eval condition` |
| `silent` | kept | nothing |
| `propagate` | **the payload is dropped** | one line at error level: `failed processing traces` |

This confirms what the design recorded: `ignore` continues and does not drop the
record. One detail is new: it logs at warn, not error, so a log alert on errors
alone would not see it.

## What the run changed

- **All-zero ids.** The toy generator produced one trace with an all-zero trace
  id. The Collector emitted its spans with no trace id at all, and TellGap's
  reader accepted them. OTLP prints an all-zero id as absent; it identifies
  nothing. The reader now rejects an all-zero trace or span id as an input error
  and treats an all-zero parent as a root. The generator no longer makes one, so
  the committed examples changed with it.
- **The conformance note** described above.
- **The translation** uses equalities, not a membership test.

## What this does not show

- It covers **this translation**, on **this Collector version**, with only `batch`
  in the pipeline. A team's Collector has other processors, and a change to any
  of them can move records in ways no policy expresses.
- Attribute conditions are verified with **string values only**.
- The direction checked is "same policy, same output". Whether a team's
  hand-written Collector configuration matches a TellGap policy is for them to
  keep true; TellGap reads the policy, not the Collector's configuration.
- The real records come from one demo application under scripted traffic.

## Reproducing

`conformance/README.md` has the commands. The run needs Docker and the standard
library only, and takes a few minutes.
