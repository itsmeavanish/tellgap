# Demonstration storyboard

How to show TellGap in ninety seconds, and in six minutes. Each beat names what
is on screen, the command, and what it must print. Everything runs on the
committed examples. The run on recorded OpenTelemetry Demo spans is in
[`real-data-slice.md`](real-data-slice.md).

To record it, `demo/ninety_seconds.py` is a teleprompter: it clears the screen,
prints what to say for each beat, runs the command through the real `tellgap`,
and waits for Enter. Pass `--real-corpus <directory>` to include the beat on
recorded spans.

The closing line, every time:

> A pass means no collision on this corpus. A fail is a reproducible witness.

## Ninety seconds

| # | On screen | Run | Must show |
| --- | --- | --- | --- |
| 1 | One failed checkout, two causes | `tellgap demo --candidate drop-provider-call.json` | A declined card and an unreachable provider, side by side in the witness |
| 2 | A pull request with a telemetry change | Open the diff of `examples/policies/collector.json`: one rule added, `drop-provider-call` | The change is small and looks harmless |
| 3 | The failing check | `tellgap check examples/corpus --base examples/policies/baseline.json --candidate examples/policies/drop-provider-call.json` | `payment_failure / payment_unreachable … regression`, the two traces, **exit 1** |
| 4 | The one-line repair | Apply what the report says: remove the rule. Re-run | **exit 0** |
| 5 | Scope | One sentence on screen | "A pass means no collision on this corpus. A fail is a reproducible witness." |

## Six minutes

Everything above, then:

| # | Beat | Run | Must show |
| --- | --- | --- | --- |
| 6 | A harmless change | `tellgap check examples/corpus --base examples/policies/baseline.json --candidate examples/policies/drop-email.json` | All pairs `unaffected`, **exit 0** |
| 7 | Masking is not loss | `tellgap check examples/corpus --base examples/policies/baseline.json --candidate examples/policies/mask-provider-status.json` | **exit 0**: the evidence never read the masked value |
| 8 | An existing ambiguity | `tellgap audit examples/corpus --policy examples/policies/drop-provider-call.json` | **exit 1**, `collision_found`: the policy cannot tell two classes apart, whoever changed it |
| 9 | A change the baseline could not judge | `tellgap check examples/corpus --base examples/policies/drop-provider-call.json --candidate examples/policies/drop-provider-call.json` | The colliding pair is `persistent`, not a regression: **exit 0**, because the baseline could not separate it either |
| 10 | An unstable corpus | `tellgap check examples/corpus-unstable --base examples/policies/baseline.json --candidate examples/policies/drop-email.json` | `unevaluable (unstable)` for `provider_busy`, **exit 3**: not a pass, not a failure of the change |
| 11 | An incomplete capture | `tellgap check examples/corpus-incomplete --base examples/policies/baseline.json --candidate examples/policies/drop-email.json` | `unevaluable (incomplete)`, **exit 3** |
| 12 | Two rules that only work together | `tellgap check examples/corpus --base examples/policies/baseline.json --candidate examples/policies/drop-provider-and-retries.json` | Three regressions; repair gives back **both** rules |
| 13 | Overlapping rules | Add `--candidate examples/policies/overlapping-drops.json --cost-mode volume` | Cost 15 together, 0 for either alone: costs are measured, not summed |
| 14 | Insufficient evidence in strict mode | `tellgap enforce --exit-code 3 --on-insufficient fail` | Job fails; with `warn` it passes with a warning |
| 15 | Why deterministic first | One sentence | The statistic is research; the witness is a fact |
| 16 | Scope again | | The closing line |

## Beats that are not available yet

- **A real Collector edit.** Beats 2 to 4 use `examples/policies/collector.json`,
  TellGap's representation of the change. It agrees with the Collector on the
  same records ([docs/conformance.md](conformance.md)), but the recording would
  be stronger with a real `otelcol` configuration being edited.
- **The cases run live on the real workload.** They have been run
  ([docs/real-data-slice.md](real-data-slice.md)) and the reports are committed,
  but the capture files are not in the repository, so a recording would need them
  on the machine.
- **The acknowledgement flow.** Not shipped; an override nobody can police is
  not an override (`action/README.md`).

## The dogfood pull request

The repository judges its own telemetry change. A pull request that edits
`examples/policies/collector.json` runs the action through
`.github/workflows/telemetry-check.yml`.

1. A branch adds `drop-provider-call` to `collector.json`. The TellGap job fails
   and the job summary carries the witness.
2. The suggested restoration is applied on the same branch. The job passes.
3. The pull request is merged with a change that keeps every pair apart.

Done, once: [pull request #1](https://github.com/itsmeavanish/tellgap/pull/1).
The check rejected the change
([run](https://github.com/itsmeavanish/tellgap/actions/runs/50382563562)), the
suggested restoration was applied, and the check passed
([run](https://github.com/itsmeavanish/tellgap/actions/runs/50383015289)). The
pull request was merged on 2026-12-19.
