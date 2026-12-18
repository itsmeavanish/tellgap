# Security policy

## Supported versions

| Version | Supported |
| --- | --- |
| `main` | Yes |
| tagged releases | The latest |

## Reporting a vulnerability

Please do not open a public issue for a vulnerability. Use GitHub's private
vulnerability reporting on the repository ("Security" tab, "Report a
vulnerability"), or a draft security advisory if reporting is not enabled.
You can expect an initial reply within a week.

## What TellGap does with data

- It reads files from local paths it is given: a corpus, two policies and an
  optional analysis configuration.
- It makes no network calls and has no runtime dependencies.
- It writes reports where it is told to (`--json`, `--markdown`, `--summary`) and
  nothing else. `tellgap demo` writes a temporary example.

## What reports contain

- Evidence keys: `service/name[status]` strings taken from the recorded spans,
  and counts. In a public repository, or for a confidential corpus, pass
  `--redact`; the action does so automatically when the repository is public.
- Scenario, capture and failure-class names from the manifests.
- Trace ids and slots only when `--reveal-identity` is passed. The action never
  passes it.
- Attribute values never.

## Corpora

- A corpus is a set of recorded traces from your system and is **confidential by
  default**. Each manifest must carry a sensitivity classification:
  `synthetic`, `public` or `confidential`.
- Do not commit a confidential corpus. Do not use one in a workflow that runs
  with privileges a pull-request author can influence (`pull_request_target`,
  or any token wider than `contents: read`).
- Scrubbing happens at capture time; TellGap does not scrub. A corpus marked
  `public` is a claim made by whoever captured it.
- Report artifacts may contain evidence keys. Keep retention short; the action
  defaults to 14 days and refuses more than 90.

## Design choices that matter here

- The job needs `permissions: contents: read` and nothing else.
- The baseline is read from an exact commit SHA, with credentials not persisted
  in that checkout.
- Third-party actions are pinned to full commit SHAs. `tests/test_workflows.py`
  fails if one is not.
- No AI in the decision path: nothing about a corpus leaves the machine.
