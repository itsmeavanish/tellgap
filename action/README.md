# Using the TellGap action

`uses: ./action` in a workflow of the repository that keeps the telemetry policy.
From another repository, reference the action at a release tag:
`uses: itsmeavanish/tellgap/action@v0.1.0`.

```yaml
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

## What it does

1. Resolves the base commit: `github.event.pull_request.base.sha` on pull
   requests, otherwise the `base-sha` input. It never compares against a moving
   branch name.
2. Checks out that commit into `.tellgap-base/` inside the workspace, sparsely,
   for the baseline policy only, without keeping credentials.
3. Installs TellGap from the action's own repository checkout, so the action and
   the tool are always the same version.
4. Runs `tellgap check` and writes the Markdown summary to the job summary, the
   full text output under a collapsible section, and the JSON and Markdown
   reports to an artifact.
5. Applies enforcement with `tellgap enforce` and records the outcome.

## Inputs

| Input | Default | Meaning |
| --- | --- | --- |
| `corpus` | required | Corpus directory in the workspace |
| `baseline-policy` | required | Policy path **inside the base commit**. It must exist there |
| `candidate-policy` | required | Policy path in the workspace |
| `analysis` | none | Analysis configuration in the workspace. Default `CORPUS/analysis.json`, else TellGap's defaults |
| `base-sha` | none | Base commit for events that are not `pull_request` |
| `python-version` | `3.12` | |
| `cost-mode` | `uniform` | `uniform` or `volume` |
| `max-units` | `16` | |
| `max-evaluations` | `20000` | |
| `verify-with` | none | A separate capture set to check a suggested restoration on |
| `on-insufficient` | `warn` | `warn` or `fail` for exit 3 |
| `redact` | `auto` | `auto` redacts evidence keys unless `github.event.repository.private` is true; `true` and `false` force it |
| `artifact-name` | `tellgap-report` | |
| `artifact-retention-days` | `14` | At most 90; the action refuses more |

## Outputs

| Output | Value |
| --- | --- |
| `exit-code` | The code TellGap returned: 0, 1, 2 or 3 |
| `outcome` | `pass`, `fail`, `warn` or `input_error`, after enforcement |
| `report` | Path of the JSON result |

## Enforcement

| TellGap exit | `on-insufficient: warn` (default) | `on-insufficient: fail` |
| --- | --- | --- |
| 0 no regression on the corpus | pass | pass |
| 1 regression found | job fails | job fails |
| 2 input error | job fails | job fails |
| 3 insufficient evidence | **warning**, job passes | job fails |

Start with `warn`. Switch to `fail` once the corpus repeats reliably, so that a
corpus that has quietly stopped repeating cannot let changes through untested.

## Security

- The job needs `permissions: contents: read` and nothing else.
- Third-party actions are pinned to full commit SHAs.
- The baseline is read from an exact SHA with credentials not persisted.
- Reports can carry evidence keys (`service/name[status]`). In a public
  repository the action redacts them automatically. Trace ids and slots are
  never written by the action.
- Do not use confidential corpora on `pull_request_target` or with any token a
  pull request author can influence. The action is designed for `pull_request`.

## What is not shipped

An acknowledgement label that lets a approved reviewer override a regression.
It is left out because approver identity cannot be enforced with read-only
permissions; an override that anyone can apply is not an override.

## Status

The shell steps are run locally by `tests/test_action.py` with GitHub's
expressions filled in. The whole action has run on GitHub once, on this
repository's [pull request #1](https://github.com/itsmeavanish/tellgap/pull/1):
a breaking change failed the job with a witness, and the suggested restoration
passed it. What that does not cover is listed in `docs/limitations.md`.
