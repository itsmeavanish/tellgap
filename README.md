# TellGap

**A test for your telemetry.** TellGap fails a pull request when a change to the
logging or tracing setup would make two recorded failures impossible to tell
apart, and shows the two traces that have become indistinguishable.

> A pass means no collision on the evaluated corpus. A fail is a reproducible witness.

```
$ tellgap check examples/corpus --base examples/policies/baseline.json \
                                --candidate examples/policies/drop-provider-call.json
…
pair                                             type            baseline  candidate verdict
healthy / payment_failure                        detection       apart     apart     unaffected
healthy / payment_unreachable                    detection       apart     apart     unaffected
…
payment_failure / payment_unreachable            discrimination  apart     collides  regression
…

witnesses
  payment_failure / payment_unreachable (regression, 2 shared)
    W1 both now carry: checkout/process[OK], email/send[UNSET], frontend/checkout[ERROR], payment/charge[ERROR]
       at baseline only payment_failure had: payment/provider-call[OK]
       at baseline only payment_unreachable had: payment/provider-call[ERROR]

repair: optimal · give back 1 rule(s) · cost 1.0 (uniform) · 1 subset(s) evaluated
  restore drop-provider-call: drop_spans when {"name": ["provider-call"], "service": ["payment"]}

exit 1 · regression_found
```

The change dropped the payment provider call. A declined card and an unreachable
provider now leave the same spans behind. The check names both traces, shows
what each looked like before, and says which rule to give back.

## Why

Someone changes the Collector or the instrumentation to cut cost: drop a noisy
span, mask an attribute, sample. The dashboards still work. Weeks later an
incident takes hours longer because two causes of the same symptom now look
identical on the trace. Nobody could have checked that in review, because
checking it means replaying known failures.

That replay is what TellGap does. You record how your system fails (a corpus),
and every pull request that changes telemetry is tested against it.

## Quick start

Python 3.12 or later. No runtime dependencies.

```bash
git clone https://github.com/itsmeavanish/tellgap.git
cd tellgap
python -m pip install .
tellgap demo            # writes a small example, then fails it on purpose
```

Or on the committed example, with a change that loses nothing:

```bash
tellgap check examples/corpus \
  --base examples/policies/baseline.json \
  --candidate examples/policies/drop-email.json
# exit 0 · no_regression_on_corpus
```

| Exit code | Name | Meaning |
| --- | --- | --- |
| `0` | `no_regression_on_corpus` | No blocking pair regresses. Says nothing about traffic that was not recorded |
| `1` | `regression_found` | A pair that was apart is not any more. The report names the traces |
| `2` | `input_error` | The corpus, policy or analysis cannot be read or is inconsistent |
| `3` | `insufficient_evidence` | The corpus cannot decide: it does not repeat, a capture is incomplete, or nothing separates the classes even at baseline |

## How it works

1. **Corpus.** Recorded failures with labels: healthy, and each way the system
   fails. Every capture has a manifest stating what was captured, how the label
   was verified and how complete the capture is.
2. **Scope.** One observation is one trace.
3. **Selection.** Which traces are compared, decided on the unfiltered capture.
4. **Representation.** Which keys are evidence: counts of `service/name[status]`
   by default. Identity and timing are never evidence.
5. **Engine.** Two failure classes are *apart* when no observation of one carries
   the same evidence as any observation of the other. A regression is a pair
   that was apart under the baseline policy and is not under the candidate.

The engine is set arithmetic over recorded spans. No model and no threshold: the
same inputs always give the same answer.

The corpus records facts. An [analysis configuration](docs/contracts.md#analysis-configuration)
records how to read it. The [policy](docs/contracts.md#policy) is TellGap's small
representation of the telemetry change: ordered, record-local rules that drop a
span, drop an attribute or mask one.

## In a pull request

```yaml
# .github/workflows/telemetry-check.yml
name: Telemetry check
on: pull_request
permissions:
  contents: read
jobs:
  telemetry:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09 # v5
        with:
          persist-credentials: false
      - uses: ./action
        with:
          corpus: telemetry/corpus
          baseline-policy: telemetry/collector.json
          candidate-policy: telemetry/collector.json
```

The action takes the baseline from the base commit's exact SHA, runs read-only,
writes the Markdown summary to the job, uploads the JSON report and applies
enforcement: exit 1 and 2 fail the job, exit 3 warns by default and fails with
`on-insufficient: fail`. Evidence keys are redacted automatically unless the
repository is private. From another repository,
`uses: itsmeavanish/tellgap/action@v0.1.0`. See
[action/README.md](action/README.md).

This repository runs its own action on `examples/policies/collector.json`
whenever a pull request touches the examples.

## What is verified, and what is not

| Claim | Evidence |
| --- | --- |
| Verdicts match a direct set computation | Property test against a brute-force oracle on random corpora ([tests/test_compare.py](tests/test_compare.py)) |
| Exit-code contract, including precedence | End-to-end command-line tests |
| Repeated runs are byte-identical | Test, and five runs at three corpus sizes in the benchmark |
| The examples show what the docs say | Tests on the committed examples, which regenerate byte for byte from the generator |
| Cost on synthetic corpora | [docs/benchmark.md](docs/benchmark.md): 25,000 traces load in 12.6 s and evaluate in 3.9 s |
| The acceptance cases on a real workload | [docs/real-data-slice.md](docs/real-data-slice.md): real OpenTelemetry Demo spans, 3 scenarios × 5 executions × 20 checkouts. The five executions of each scenario repeat exactly; a harmless change passes, a breaking change fails with a witness, the suggested repair is the cheapest rule, an unstable corpus exits 3 |
| Agreement with the Collector | [docs/conformance.md](docs/conformance.md): the same records through TellGap and through the pinned Collector 0.167.0. 21 of 21 runs agree, 87,339 records compared, including 28,733 recorded Demo spans; the toy-record half runs as a CI job. Outside the verified subset: attribute conditions on values that are not strings |
| The GitHub Action on GitHub | [Pull request #1](https://github.com/itsmeavanish/tellgap/pull/1): the check rejected a breaking change with a witness ([run](https://github.com/itsmeavanish/tellgap/actions/runs/50382563562)) and passed after the suggested restoration ([run](https://github.com/itsmeavanish/tellgap/actions/runs/50383015289)). [Pull request #2](https://github.com/itsmeavanish/tellgap/pull/2), after the repository became public, passed with every evidence key redacted ([run](https://github.com/itsmeavanish/tellgap/actions/runs/50503432501)) |
| CI on Linux, Python 3.12 and 3.13 | Green on the same pull request. The first run on GitHub found a Windows-only path check and a checkout path the action could not use; both are fixed |
| **The research track** | **Not implemented.** Estimand and pre-registration are recorded in [docs/decisions/0007](docs/decisions/0007-research-estimand.md) and [experiments/](experiments/) |

The v0.1.0 acceptance criteria in `docs/design.md` section 22 are met, each with
the reading stated where it needed one. Everything a reader should know before
relying on TellGap is in [docs/limitations.md](docs/limitations.md).

## Repository

| Path | Contents |
| --- | --- |
| `src/tellgap/` | The package: `ingest`, `observe`, `policy`, `corpus`, `compare`, `repair`, `report`, `cli` |
| `action/` | The GitHub Action |
| `examples/` | The toy corpus and policies shown above |
| `tests/` | Tests, including property tests against a brute-force oracle |
| `benchmarks/` | Measured figures, reproducible |
| `docs/` | [Contracts](docs/contracts.md), [limitations](docs/limitations.md), [benchmark](docs/benchmark.md), [real-data slice](docs/real-data-slice.md), [conformance](docs/conformance.md), [demo storyboard](docs/demo.md), [decision records](docs/decisions/) |
| `experiments/` | The research track (estimand and pre-registration, no code yet) and the scripts that built and ran the real-data slice |
| `conformance/` | The run against a pinned Collector: the translation, the cases, the runner |
| `reference/` | The original prototype, unchanged, kept as the reference mode |

## Development

```bash
python -m pip install -e .[dev]
python -m pytest
python benchmarks/run.py --scales 100 --runs 3
python scripts/regenerate_examples.py --check
```

[CONTRIBUTING.md](CONTRIBUTING.md) has the conventions; [CHANGELOG.md](CHANGELOG.md)
what changed.

## The reference mode

The original prototype is kept unchanged under `reference/`. Python 3.10 or
later, standard library only:

```sh
cd reference
python verify_start.py
```

Expected: ten tests pass, eight reference runs match the saved outputs, and the
last line is `All requested checks passed.`

## Licence

Apache-2.0. The project was called TraceGap while it was being designed; an
unrelated tool holds that name, so it is TellGap
([why](docs/decisions/0012-license-and-name.md)).
