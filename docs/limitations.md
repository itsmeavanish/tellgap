# Limitations

What TellGap does not know, cannot do, or has not been shown to do. Read this
before relying on a green check.

## A pass covers only the corpus

Exit 0 means no blocking pair regressed **on the recorded captures**. It is not a
statement about traffic, failure modes or services that were not recorded. The
size and honesty of the corpus bound the meaning of every pass.

## The corpus has to be built

TellGap needs labelled, recorded failures: a healthy scenario and each fault,
captured several times. That is real work, and it is the price of an exact
answer. Teams without fault injection have nothing to replay yet.

## Real systems often fail the repeatability screen

Two executions of the same scenario must leave the same evidence multiset, per
`required_repeats`. Live systems vary: retries, caching, background work. When
they vary, TellGap exits 3 and names the scenario rather than guessing. Making a
corpus repeat usually means narrowing the selection to the part of the trace that
the fault determines, or driving a deterministic workload. The toy corpus
repeats because it is generated, not because repeating is easy.

## One shared evidence vector is a collision

Set disjointness is strict on purpose: one recorded instance of two causes with
identical evidence is a real loss. But it also means a single odd trace can fail
a change. `collision_fraction` says how much of each class collides.

## Evidence is structural

V1 representations count spans by service, name, status and parent-child edge.
Attribute values are not evidence unless a policy rule reads them. Failures
visible only in attribute values, log text or metrics are invisible.

## Scope is one trace

Nothing is compared across traces or services. A failure that shows up only as a
missing downstream request, with no span on either side, is out of reach.

## The policy covers three kinds of change

`drop_spans`, `drop_attribute` and `mask_attribute`, record-local and ordered.
Sampling, batching, and instrumentation changes in application code are not
represented unless they can be expressed as those rules. A change outside the
representation is simply not checked, and TellGap does not know it happened.

## Offline evaluation agrees with one Collector, under one translation

TellGap evaluates its own representation of the change. A record-by-record run
against the pinned Collector 0.167.0 agrees on every case of the verified
subset, on toy records and on the recorded Demo spans
([docs/conformance.md](conformance.md)). That is a bounded claim:

- It covers the translation in `conformance/translate.py`, with only `batch` in
  the pipeline. A real Collector has other processors.
- It covers attribute conditions on **string values only**. For a value that was
  not a string, TellGap matches on rendered text and the Collector does not.
  TellGap then reports a drop the Collector does not make, which can add a
  collision and cannot hide one. TellGap says so in the result whenever a rule
  touches such a value.
- TellGap reads the policy, not a team's Collector configuration. Keeping the two
  in agreement is the team's job.

## A suggested restoration is a suggestion

The repair search gives back candidate rules until the regressed pairs are apart
again. It is exact up to 16 units, labelled `optimal` only when every subset was
considered or validly ruled out, and it can overfit the corpus: `--verify-with`
exists for that. Restoring can also re-create a collision
([ADR 0013](decisions/0013-restoration-not-monotone.md)), so the search does not
assume more restoration is always better. A restoration never clears the check;
apply it and run again.

## Shown on one real workload, in steady state

The acceptance cases ran on real OpenTelemetry Demo spans
([docs/real-data-slice.md](real-data-slice.md)): 300 of 300 checkouts captured,
five identical executions per scenario, a harmless change passing, a breaking
change failing with a witness, and an unstable corpus exiting 3. That is one
workflow of one demo application on one machine, after warm-up, with a scripted
client. It is evidence that real captures can repeat, not that yours will. It
says nothing about repeatability across stack launches, under load-generator or
browser traffic, or under capture loss.

## A corpus's labels decide what the gate protects

Whether two faults count as the same symptom is a decision made when the corpus
is built, and it decides whether their collision blocks the pull request. In the
real-data slice both payment faults were labelled `checkout_failed`, so a change
that made them indistinguishable was a regression. With different symptoms the
same change would have passed. There is no correct labelling independent of what
an operator needs to tell apart.

## The research track is not implemented

The distributional analysis (overlap estimators, heterogeneity screen,
bootstrap, Holm correction, calibration) exists as decisions and a
pre-registration, not code. Nothing in the gate depends on it.

## The GitHub Action has run only on this repository

The action ran end to end on [pull request #1](https://github.com/itsmeavanish/tellgap/pull/1):
it rejected a breaking telemetry change with a witness
([run](https://github.com/itsmeavanish/tellgap/actions/runs/50382563562)) and
passed after the suggested restoration
([run](https://github.com/itsmeavanish/tellgap/actions/runs/50383015289)). That
first run also showed that `actions/checkout` refuses a path outside the
workspace, which no local test could.

Once the repository was public, [pull request #2](https://github.com/itsmeavanish/tellgap/pull/2)
ran it with no policy change, and it passed
([run](https://github.com/itsmeavanish/tellgap/actions/runs/50503432501)). The
report it uploaded has `redacted: true` and no evidence key in clear: the first
run of the automatic redaction on GitHub, rather than in a local test.

Not yet exercised on GitHub: `base-sha` on events other than `pull_request`;
`verify-with`; and any repository other than this one.

## Names

Evidence keys are `service/name[status]` strings from the recorded spans. In a
public repository, or for a confidential corpus, use `--redact` (the action does
it automatically for public repositories). Trace ids and slots are included only
with `--reveal-identity`.

## Operational notes

- Corpora are confidential by default. A corpus needs a sensitivity
  classification to be published, and confidential fixtures must not run in
  untrusted pull-request execution.
- Report artifacts may contain evidence keys; keep retention short (the action
  defaults to 14 days and refuses more than 90).
- "TellGap" was free on GitHub, PyPI and the Homebrew tap when chosen. Domains
  and trademarks were not checked.
