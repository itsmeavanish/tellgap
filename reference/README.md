# TraceGap

**Would this logging change make two different failures look identical?**

A student registers once and gets two passes. The queue could have assigned the same job twice. Or the mail client could have retried after the provider delivered the first pass and the reply was lost. One fix starts with job processing and the other with retries at the provider boundary. In this example the filter hides that difference.

TraceGap compares the event counts available before and after a proposed filter. It reports each pair of previously distinguishable runs that the filter can make identical and finds a minimum-byte set of events to keep.

## Try the two-minute demo

Open `TraceGap.html` locally in a browser with JavaScript enabled. It works offline.

1. Read the two columns. The five visible counts match. In total, two pairs of scenarios become ambiguous.
2. Click **Restore minimum**. The queue granted two leases in one case and one in the other. This single event type restores both distinctions. There is still one pre-existing ambiguity between simulated 429 and 503 replies.
3. Click **Reset proposal**, then **Allow one missing record per run**. The original proposal now makes 17 pairs newly ambiguous. This is a worst-case test of whether observations *could* match, not a forecast of how often a record goes missing.
4. Change any of the checkboxes and select **Save policy** to export the current event filter. The loss allowance is a separate CLI option.

## Run it from source

Use Python 3.10 or later. The code only needs the standard library. Run these commands from the directory containing this README. On Windows, `py -3` can replace `python3`.

```sh
python3 -m unittest -v
python3 tracegap.py cases proposed.json --summary review.md
python3 tracegap.py cases policy.json
python3 tracegap.py cases proposed.json --loss 1
```

The second and fourth commands intentionally return exit status 1. The third returns 0. Invalid input returns 2. Standard output contains JSON, including a suggested replacement policy in `policy_after_repair`. The optional Markdown summary is appended to the indicated file.

To regenerate the bundled examples, run `python3 ticket_demo.py`, then `python3 make_report.py`. These overwrite the demo run files and HTML. The report is specific to the twelve ticket scenarios. Keep other datasets in their own directories and use the CLI for them.

## Make a pull request fail

Use the contents of this directory as the repository root, including the hidden `.github` folder. The example workflow checks `policy.json` against the complete stored fixtures on pull requests. Replace its contents with `proposed.json` on a branch. The failed job's summary should explain both new ambiguities. Remove `queue/lease` from the drop list to make the check pass.

This example compares full fixtures with the candidate drop list. It does not parse Git diffs, compare two Collector configurations, or post comments. To isolate a real change, capture the same workload with a baseline and candidate pipeline and compare what each retains.

## What was measured

The local SQLite program models an outbox, a queue, worker leases, send attempts and delivery to an inbox. No network requests or real messages are involved. Each scenario has one deterministic run.

| Event policy | Pairs distinguishable out of 66 | Compact record bytes retained |
| --- | ---: | ---: |
| All 11 event types | 65 | 5,528 |
| Drop six event types | 63 | 2,524 |
| Keep queue/lease as well | 65 | 3,004 |

At zero loss, the repaired policy drops 2,524 bytes, about 45.7% of the original. Sizes are the sums of compact UTF-8 JSON log records. They exclude resource envelopes, compression, indexes and pricing. Restoring worker/started would work too but costs 504 bytes versus 480 for queue/lease.

## Test another workflow

Use a directory per known scenario and a file per run, for example `my-cases/timeout/run-01.jsonl` and `my-cases/success/run-01.jsonl`. Each nonblank line is one OTLP JSON log export with a resource attribute `service.name` and a nonempty `eventName` on each log record. This reader accepts a limited subset. Example line below.

```json
{"resourceLogs":[{"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"queue"}}]},"scopeLogs":[{"logRecords":[{"eventName":"lease","severityNumber":9}]}]}]}
```

A policy is a JSON object such as `{"drop":["queue/lease"]}`. Run `python3 tracegap.py my-cases my-policy.json`. Keep the workload and observation window comparable. Exclude fault labels from emitted names. Pairwise checks skip runs with the same label. Never put private log contents into public fixtures.

Only counts of service and event names enter the comparison. Payloads, attributes other than the service name, timestamps, identifiers and order cannot distinguish two observations. This can miss real clues. Unrelated background traffic can also separate two observations by accident. Run repeat trials before relying on the result.

## How the check works

For every pair of runs with different labels, take the smaller count for each event. That is the largest shared observation obtainable by deleting records. Sum the deletions needed from each run separately. If both sums are within the loss allowance, those observations can match. The check reports a regression only when the full event set previously separated the pair under the same allowance.

The repair search enumerates subsets of removed event types that differ on affected pairs. It minimizes added record bytes, then the number of types, then alphabetical order. Search is exponential and capped at 18 relevant candidates. Pair comparisons grow quadratically with the number of runs. This is designed for small, labelled regression suites.

## Turn it into a portfolio project

- **Week 1**. Reproduce the two delivery bugs with a separate queue worker and a local HTTP mail stub. Make the stub commit and drop a reply. Ask another developer to identify the cause using only the filtered output.
- **Weeks 2–3**. Send one saved stream through two real OpenTelemetry Collector configurations. Map selected stable log templates to event names where needed. Compare base and candidate output using the same input runs. Keep each replay aligned with its labelled scenario.
- **Weeks 4–5**. Use the [OpenTelemetry Demo fault flags](https://opentelemetry.io/docs/demo/feature-flags/). Compare a disconnected Kafka consumer with a throttled consumer and extra producer sends. Both can grow lag. Collect repeated trials under matched traffic and a separate set under changed load. Make sure the original signals distinguish the faults before testing the filter.
- **Week 6**. Publish one reproducible failing pull request, the configuration fix and results on held-out runs. Report new ambiguities, false alarms on harmless changes, retained bytes and CI runtime. Show a case that the tool cannot resolve. A useful failure report names the affected services and the exact missing evidence.

For comparison, [Log20](https://www.eecg.toronto.edu/~stumm/Zhao-SOSP17.html) studies log placement for distinguishing code paths. [Tracetest](https://github.com/kubeshop/tracetest/blob/main/docs/docs/concepts/tests.mdx) tests assertions over traces. TraceGap focuses on the pair of incidents a proposed filter would make indistinguishable and a concrete repair.
