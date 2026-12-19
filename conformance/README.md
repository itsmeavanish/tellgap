# Conformance with the Collector

TellGap evaluates its own representation of a telemetry change. This directory
holds the run that checks whether the Collector, given the same records and a
configuration translated from the same policy, produces the same output record
by record.

The result of the run made on 2026-12-19 is in
[`docs/conformance.md`](../docs/conformance.md), with the raw report in
[`docs/conformance/`](../docs/conformance/).

| File | Purpose |
| --- | --- |
| `translate.py` | Policy to Collector configuration: one processor per rule, in order |
| `cases.py` | The cases: records, policies, and the probes that are not part of the verified subset |
| `run.py` | Starts the pinned Collector and a sink, replays the records, compares, reports |

## Running it

Needs Docker and nothing beyond the Python standard library. It also runs as a
job of the project's own CI (`.github/workflows/ci.yml`). To run it by hand:

```bash
python3 -I conformance/run.py --out /tmp/tellgap-conformance
python3 -I conformance/run.py --out /tmp/tellgap-conformance --demo-slice <capture directory>
```

On a machine where Docker lives inside WSL, call it through `wsl -d <distro> --`,
giving the repository's path as WSL sees it, and set `MSYS_NO_PATHCONV=1` first
when starting it from Git Bash, which would otherwise rewrite that path.

`--demo-slice` adds the three real-data policies run on the recorded
OpenTelemetry Demo spans. `--only a,b` runs named cases. The exit code is 0 only
if every case of the verified subset agrees.

## Reading the output

- `report.md` and `report.json`: one row per case and error mode.
- `<case>.<mode>.collector.yml`: the configuration the Collector ran.
- `<case>.<mode>.collector.log`: what it logged.
- `<case>.<mode>.bodies.jsonl`: what it exported, as received.

## Rules for changing this

- A case joins the verified subset only by agreeing. A probe records a difference;
  it never becomes a dependency.
- When a run disagrees, the first question is whether the translation expresses
  the policy. The second is whether TellGap is wrong. Both are findings.
- The pinned image moves only together with a new full run.
