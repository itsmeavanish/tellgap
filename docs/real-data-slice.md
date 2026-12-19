# Real-data slice: TellGap on the OpenTelemetry Demo

The design's riskiest unknown was whether real captures repeat well enough for a
deterministic gate. This is the result: real spans from the OpenTelemetry Demo
("Astronomy Shop"), captured through its own Collector, then run through the real
`tellgap` code. Reports for every case are in [`real-data/`](real-data/).

## What was captured

| | |
| --- | --- |
| Application | `open-telemetry/opentelemetry-demo`, `main` at `64e6e8d48ea10d91f2e221d62b727f0c74440ef8` |
| Subset | 14 containers: frontend-proxy, frontend, checkout, cart, valkey-cart, currency, email, payment, product-catalog, astronomy-db, shipping, quote, flagd, otel-collector |
| Collector | `opentelemetry-collector-contrib` 0.167.0, upstream traces pipeline plus one added OTLP/JSON exporter |
| Images | Upstream prebuilt `latest-*`, recorded by digest in every capture manifest. Every `latest-*` digest differs from the `3.2.0-*` release tag |
| Scenarios | The Demo's own feature flags: `healthy`; `payment_failure` (`paymentFailure` at 100%); `payment_unreachable` (`paymentUnreachable` on). `checkout` and `payment` are restarted after the flag change |
| Workload | A scripted HTTP client: per checkout two cart calls and one `POST /api/checkout`, fresh user each, with its own W3C trace id. No browser, no load generator |
| Executions | 5 per scenario, 20 checkouts each, after 3 warm-up checkouts. Measured run 2026-12-18 20:18 to 20:37 UTC, one machine, one session |
| Labels, verified | The flagd value and the `feature_flag.evaluation` event on every PlaceOrder span agree with the label in all 300 measured traces |
| Capture files | 15 files of raw OTLP/JSON bodies, 26.3 MB. **Not in this repository**; see "Reproducing" |

The capture was made by an automated run whose own record is `RUN.md` and
`analysis/NOTES.md` in the capture directory. Everything below was then recomputed
by TellGap, independently of that analysis.

## The three questions

| Question | TellGap's answer |
| --- | --- |
| **Completeness** | 300 checkouts issued, 300 aligned with a captured checkout trace, 20 of 20 in every execution. Every capture is marked complete |
| **Repeatability** | The screen passes for all three scenarios under the baseline and under both policies, at `required_repeats: 5`: the five executions of each scenario leave the same evidence multiset |
| **Distinguishability** | Every pair is apart at baseline. After dropping all `payment` spans every pair is still apart. After also dropping the `frontend` and `frontend-proxy` spans, the two failure classes collide |

## The acceptance cases, on the real workload

Corpus `otel-demo-checkout-slice`: 15 captures, 3 scenarios, 3 failure classes.
Scope `trace`, representation `K1`, selection "a trace holding the checkout
service's PlaceOrder span".

| Case | Policy change | Result |
| --- | --- | --- |
| Harmless change | Drop all `payment` spans | **Exit 0.** Nothing regresses. The two failure classes stay apart on a thin margin: of 27 evidence entries, 25 are now identical |
| Failing change | Also drop `frontend` and `frontend-proxy` spans | **Exit 1.** `payment_failure` vs `payment_unreachable`: all 100 observations of each are now indistinguishable from the other class |
| Repair | Suggested by the check | **Optimal: give back `drop-payment`.** 400 values returned, against 600 for `drop-frontend-proxy` and 1,700 for `drop-frontend` |
| Existing ambiguity | Audit of the baseline | **Exit 0, no collision.** This workload has no pair the baseline cannot tell apart |
| Unstable corpus | The same corpus plus each scenario's warm-up execution | **Exit 3.** All three scenarios fail the screen as `unstable`; nothing is reported as a pass |

The witness of the failing change is worth reading in full
([`failing_change.md`](real-data/failing_change.md)). Under the candidate both
classes carry the same 21 entries. At baseline, only `payment_failure` had
`payment/oteldemo.PaymentService/Charge[ERROR]`, `payment/charge[ERROR]`,
`frontend/POST /api/checkout[UNSET]` ×2 and `frontend-proxy/POST[UNSET]`; only
`payment_unreachable` had `frontend/POST /api/checkout[ERROR]` ×2 and
`frontend-proxy/POST[ERROR]`. The frontend answers a declined card with HTTP 422
and an unreachable payment service with HTTP 500; 4xx leaves the HTTP server
spans UNSET and 5xx marks them ERROR.

### What the unstable case is, and is not

The warm-up execution holds three checkouts rather than twenty, and its first
checkout carries first-use spans (`frontend dns.lookup`, `tcp.connect`, the
first flagd lookups): 18 more spans than steady state. So the six executions of a
scenario do not repeat, and TellGap says so instead of passing. The differing
count alone is enough to fail the screen; the first-use spans are the mechanism
that would make a full-length early execution differ as well. A capture set that
starts measuring before the stack has settled will not pass, and that is the
intended behaviour.

## Choices made, and what they mean

- **Both faults carry the symptom `checkout_failed`.** To a caller, both fail the
  order. Their pair is therefore a discriminating one and blocks. Had they been
  given different symptoms (HTTP 422 and HTTP 500), the same collision would be
  informational and would not block. The symptom is a decision by whoever builds
  the corpus, and it decides what the gate protects.
- **The corpus is classified `public`.** It is open-source software under scripted
  traffic, with user ids made up by the probe. That is a judgement, recorded in
  every manifest.
- **Policies were applied offline.** No retention policy was active during
  capture. TellGap evaluated its own representation of the change; the same
  three policies were then run through the pinned Collector on the same spans
  and produced identical output ([docs/conformance.md](conformance.md)).

## Against the v0.1.0 acceptance criteria

From `docs/design.md` section 22.

| Criterion | Status |
| --- | --- |
| The five cases on the real workload | **Met**, with the reading above: four shown, and "existing ambiguity" shown as its absence |
| Every gated scenario repeats identically over 5 executions in both views | **Met** for this workload, in steady state |
| Capture completeness at least 90% against the oracle | **Met**: 100% |
| Conformance passes for every V1 construct | **Met** ([docs/conformance.md](conformance.md)): every case of the verified subset agrees with the pinned Collector, on toy records and on the Demo spans |
| Exit-code contract tests, including precedence | **Met** |
| Repeated runs give identical output digests | **Met** |
| Benchmark report published with measured figures | **Met** |
| Blind pilot and distributional blocking | Not required |

The reading of "existing ambiguity" as its absence is the one judgement in
that table.

## Limits of this evidence

- One machine, one session, 100 traces per scenario, steady state after warm-up.
- Not tested: repeatability across separate stack launches, with the Demo's load
  generator or browser traffic running, on the `3.2.0` release images, or with
  capture loss.
- `K1` is a coarse view. It ignores attributes, events, timing and span topology
  on purpose; it is the level at which these questions were asked.
- Three scenarios of one workflow in one demo application. A real service will
  have more failure classes, noisier traces and, most likely, a harder time
  repeating.

## Reproducing

The capture files are on the author's machine and are too large to commit
lightly. With the capture directory at hand:

```bash
python experiments/real-data-slice/run.py --slice <capture directory> --out <output directory>
```

It builds the corpora with `build_corpus.py` (every manifest value taken from the
capture run's records; the capture digests are checked against them), runs the
four cases through `tellgap`, and writes the same reports that are committed
here. To recapture, follow `RUN.md` in the capture directory: it needs Docker and
about 19 minutes.
