# TraceGap | Engineering handoff

**A pull request check for the evidence engineers need to diagnose incidents.**

Start here if this is your first session. This guide and the supplied source directory contain the project context. The starter is a working local experiment. The first development milestone is a comparison between two logging policies.

## The 60-second explanation

A student registers for a campus event once and receives two passes. Did the queue hand out the same job twice, or did one worker retry after the mail service successfully delivered the first pass? An engineer investigating the queue would inspect job acknowledgment and redelivery. An engineer investigating a retry would inspect the mail client's timeout handling and deduplication. Looking in the wrong place wastes time.

A proposed filter removes six event types. The remaining counts match in both runs. TraceGap replays the filter over saved examples, shows the exact evidence that disappears and finds the least expensive set of event types to restore. In this example, keeping `queue/lease` reveals two claims versus one. It also separates two other failures. That one recommendation covers both regressions.

**A passing check means** that this change preserved the distinctions the baseline could make on these runs, under the chosen loss allowance. It cannot guarantee that every future incident will be diagnosable.

**First user** — a backend engineer reviewing a change to logging volume. **Second user** — the on-call or platform engineer maintaining a library of known failures. The first useful interface is a local command with a CI summary.

| If you have… | Read or do this |
| --- | --- |
| 2 minutes | Run the start check and try the HTML demo in section 1. |
| 10 minutes | Read sections 2–5 for the exact behavior and mathematics. |
| One coding session | Implement section 6 using the ready-made acceptance cases. |
| A semester | Use sections 7–10 for integration, experiments and a public demo. |
| A fresh coding assistant | Attach the entire archive. Paste the request in section 11. |

## 1. Run it now

Extract the archive. Open the inner `TraceGap` directory as the project root. It contains `tracegap.py` and the hidden `.github` directory. Python 3.10 or later with SQLite support is sufficient. The reference run used Python 3.12. No packages, sign-in, cloud account, model key, database server or containers are needed.

**Windows PowerShell** from the folder containing the downloaded archive

```powershell
Expand-Archive -LiteralPath .\TraceGap-Session.zip -DestinationPath .\tracegap-work
Set-Location .\tracegap-work\TraceGap
py -3 --version
py -3 verify_start.py
Start-Process .\TraceGap.html
```

**WSL, Linux or macOS** from a folder containing the archive

```bash
python3 -m zipfile -e TraceGap-Session.zip tracegap-work
cd tracegap-work/TraceGap
python3 --version
python3 verify_start.py
```

If already extracted, start inside the project root and skip extraction. In Windows, use `python` if your installation lacks the `py` launcher. Use an empty destination when extracting again. In the rest of this guide, substitute `py -3` for `python3` if needed.

**Expected first run.** Ten original tests pass. Eight reference runs match the saved JSON outputs. The embedded browser dataset matches the fixtures. The last line is `All requested checks passed.` These checks run locally and leave the fixtures in place.

### Run the demo before editing code

1. Open `TraceGap.html` in a browser. Match the five visible counts in the two columns. The proposed filter removes 54.3% of record bytes.
2. Choose **Restore minimum**. The lease row changes to 2 versus 1. Two new ambiguities disappear. The policy still removes 45.7% of the original bytes.
3. Expand **What the original logs already miss**. A simulated 429 and 503 have identical event counts. Neither code is captured. To resolve this, instrument a stable response category.
4. Choose **Reset proposal** and turn on **Allow one missing record per run**. The original proposal now creates 17 new ambiguous pairs against the full event set. Click **Restore minimum** again. In this dataset all six removed types must return to preserve the full baseline under this stricter test.
5. **Save policy** exports the selected drop list. The loss tolerance stays a separate command-line setting. Save the export under a new name while experimenting.

### Run the CLI

Run the commands separately. Two intentionally fail the policy check.

```bash
python3 -m unittest -v
python3 tracegap.py cases examples/full.json
python3 tracegap.py cases proposed.json --summary review.md
python3 tracegap.py cases policy.json
python3 tracegap.py cases proposed.json --loss 1
```

| Input | Expected exit | What you should see |
| --- | ---: | --- |
| `examples/full.json` | 0 | One pre-existing ambiguity and zero new ones |
| `proposed.json` | 1 | Two new pairs, retain `queue/lease`, add 480 B |
| `policy.json` | 0 | The zero-loss repair is already applied |
| `proposed.json --loss 1` | 1 | Seventeen new pairs against full evidence |
| Unknown event in a drop list | 2 | An input error on standard error |

Standard output contains JSON for a valid analysis even when the check exits 1. `--summary` appends a Markdown report to a file, so repeated runs accumulate. The report shows up to five example pairs. The JSON retains every new pair. An exit of 0 means no **new** ambiguity under that comparison. Existing ambiguities are visible on a passing run.

## 2. What happens inside the ticket system

The demo uses an in-memory SQLite database, one fresh instance per scenario. An **outbox** is a table of work waiting to be published. A **lease** represents a worker claiming a queued job. The simulator records a claim when a handler starts. It does not implement a broker's real lease timer.

1. The API accepts a registration and normally writes one outbox row.
2. A relay loads that row and publishes a queue item.
3. A worker claims the item and starts rendering the pass.
4. The mail client makes a request. The simulated provider can commit a delivery before the client receives a reply.
5. A separate inbox row represents each delivery. Counting those rows confirms the user-visible effect independently of the diagnostic comparison.

The five SQLite tables are `outbox`, `queue`, `leases`, `requests` and `inbox`. Their parent links connect the steps. The provider, queue and worker are local Python operations. No email leaves the process.

### All twelve labelled runs

| Scenario directory | Injected behavior | Inbox rows |
| --- | --- | ---: |
| `healthy` | Process a single registration normally | 1 |
| `outbox_missing` | Skip the outbox insert | 0 |
| `publish_paused` | Read the outbox row and stop before publishing | 0 |
| `queue_stalled` | Publish one job that no worker claims | 0 |
| `render_failed` | Claim the job and stop before sending | 0 |
| `provider_busy` | Return 429 before committing delivery | 0 |
| `provider_down` | Return 503 before committing delivery | 0 |
| `outbox_duplicate` | Write two outbox rows for one registration | 2 |
| `publish_retried` | Publish a single outbox row twice | 2 |
| `queue_redelivery` | Invoke the worker twice for one queued job | 2 |
| `send_retried` | Lose the first successful reply and send again inside the same claim | 2 |
| `inbox_duplicate` | Commit two inbox rows for a single request | 2 |

### The evidence that makes the demo work

The byte column covers all twelve runs. The two count columns show just the featured pair.

| Event key | Redelivery | Send retry | Proposed filter | Bytes |
| --- | ---: | ---: | --- | ---: |
| `api/accepted` | 1 | 1 | keep | 516 |
| `db/outbox` | 1 | 1 | keep | 492 |
| `relay/loaded` | 1 | 1 | drop | 492 |
| `relay/published` | 1 | 1 | keep | 528 |
| `queue/available` | 1 | 1 | drop | 528 |
| **`queue/lease`** | **2** | **1** | **drop** | **480** |
| **`worker/started`** | **2** | **1** | **drop** | **504** |
| `mail/attempt` | 2 | 2 | keep | 504 |
| `provider/received` | 2 | 2 | drop | 516 |
| `provider/committed` | 2 | 2 | drop | 484 |
| `inbox/delivered` | 2 | 2 | keep | 484 |

The second affected pair is `queue_stalled` versus `render_failed`. Both have one publication and no send. Only the second has a lease and a worker start. Restoring either varying event type separates **both pairs** at zero loss. The lease event costs 24 fewer bytes across the sample.

The 429 and 503 runs already match before filtering. In the current code the provider returns an integer but emits no status event. Logging a status only in the message body would still leave the count-based comparison unchanged. Emit distinct stable event names such as `provider/rejected_429` and `provider/rejected_503` for a separate experiment, or deliberately extend the feature extractor.

## 3. Scope and source map

| File or directory | Role now |
| --- | --- |
| `ticket_demo.py` | `exercise(case)` runs one scenario and returns an export plus delivery count. `generate(target)` writes all examples. |
| `cases/<scenario>/run.jsonl` | Full, unfiltered event data. Each file represents a single run. |
| `tracegap.py` | `sample` parses one run. `read_cases` discovers files. `distance` evaluates a pair. `audit` finds regressions and repairs. `review` formats Markdown. `main` handles the CLI. |
| `proposed.json` | Intentionally failing example with six dropped types. |
| `policy.json` | Five dropped types. Keeps the queue lease. The workflow uses this file. |
| `test_tracegap.py` | Ten tests covering simulation, parsing, counts, loss, repairs and CLI behavior. |
| `make_report.py` and `report-template.html` | Build an offline report for precisely the twelve demo runs. The JavaScript recomputes the comparison as checkboxes change. |
| `TraceGap.html` | Prebuilt report. Its initial selection comes from `proposed.json`, independently of the workflow policy. |
| `.github/workflows/tracegap.yml` | Example pull-request and manual workflow. Runs unit tests and writes the current policy check to the job summary. |
| `README.md` | Short starter instructions. This handoff defines the recommended development sequence. |
| `verify_start.py` | Additional handoff checks. Default mode verifies the original starter. Optional milestone mode checks the proposed two-policy feature. |
| `examples/` | Full and alternate policies, eight current JSON reports, a sample review and nine future comparison targets. |

The prototype applies a JSON drop list to captured logs. It has no source-code diff analyzer, hosted service, live GitHub comment bot, general Collector configuration parser, probability model or distributed tracing engine. The name refers to evidence left by a system. The current input signal is **named logs**.

Rebuild the demo with `python3 ticket_demo.py` followed by `python3 make_report.py`. These commands overwrite bundled run files and the generated HTML. Put independent experiments in a different directory and use the CLI. Treat the Python implementation as the canonical reference. Changes to the demo's analysis also need a matching JavaScript update or a different design for the report.

## 4. Inputs and outputs

### Captures

Use one directory per known condition and one `.jsonl` file per repetition, for example `captures/timeout/run-01.jsonl` and `captures/success/run-01.jsonl`. Supply at least two labels. The loader reads immediate subdirectories in sorted order. It expects files in each. Repetitions under the same label are excluded from comparisons. The full run identity is the folder name plus the filename.

Each nonblank line contains one JSON object representing a log export. This minimal line produces one `queue/lease` observation.

```json
{"resourceLogs":[{"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"queue"}}]},"scopeLogs":[{"logRecords":[{"eventName":"lease","severityNumber":9}]}]}]}
```

Each resource needs exactly one nonempty string `service.name` without a slash. Each log record needs a nonempty string `eventName`. The parser joins them with `/` and counts occurrences across all batches of one run. It accepts this limited subset of OpenTelemetry Protocol (OTLP) JSON. Ordinary free-text application logs need an explicit mapping first. The parser does not validate the complete OTLP schema.

The input label identifies the known condition for testing. It must never become an observed event name. The classifier uses counts only. Different timestamps, IDs, request bodies, message text, severity, span structure, latency and ordering do not distinguish two runs. The byte calculation includes fields present in the record, so changing a body can change the recommended repair cost even if the evidence stays the same.

**Data quality check.** Use matched input sizes, load, duration and completion conditions. If one run processes 100 requests and another processes 10, the counts can look distinctive for the wrong reason. Capture a known injected outcome in a separate manifest. Distinguish an intentionally silent run from a missing capture. The current parser accepts some empty structures when other runs have data, so enforce collection completeness before using real exports.

### Policies

The only key is `drop`. Its value is an array of exact event keys. Unknown names fail validation. Duplicates are collapsed to a set. An empty array keeps everything. Each dropped key loses **all occurrences** across every run.

```json
{
  "drop": [
    "queue/lease",
    "worker/started",
    "relay/loaded",
    "queue/available",
    "provider/received",
    "provider/committed"
  ]
}
```

There are no regular expressions, partial sampling rates or per-run exceptions. Use `--loss L` with a nonnegative integer to model up to L additional missing records in **each run** after filtering.

### Reading a result

| JSON field | Interpretation |
| --- | --- |
| `case_files` | Number of captured runs |
| `cross_label_pairs` | Unordered run pairs with distinct labels |
| `loss_per_run` | Maximum adversarial deletions allowed independently on each side |
| `base_blind_pairs` | Pairs that can already match under the baseline |
| `new_blind_pairs` | One evidence object for each newly ambiguous pair |
| `pair` | Two run paths in stable order in an evidence object |
| `common_counts` | A concrete observation both candidate runs could produce after allowed loss |
| `removed_differences` | Relevant removed event keys with their two original occurrence counts |
| `retain` | Removed types the optimizer recommends restoring |
| `extra_record_bytes` | Added bytes to retain those event types across the dataset |
| `event_record_bytes` | Full dataset bytes grouped by event key |
| `policy_after_repair` | A new drop list. The tool leaves the input policy unchanged. |

Open `examples/expected/proposal-loss0.json` and `examples/expected/proposal-review.md` to see the machine and human views of one check.

## 5. The algorithm, from one pair to the whole suite

### A. Decide whether two runs could look identical

For the set of retained event keys, let `a[k]` and `b[k]` be their counts in the two runs. Missing keys have count zero. Only deletion is allowed. No event can be inserted or renamed by the loss model.

```python
common = {k: min(a[k], b[k]) for k in keep}
left = sum(a[k] - common[k] for k in keep)
right = sum(b[k] - common[k] for k in keep)
distance = max(left, right)
ambiguous = distance <= loss
```

**Why this is exact.** Any observation that can be produced from both runs must have at most the smaller count for every event. Taking those minima gives the largest possible common observation. Any smaller one demands at least as many deletions from each side. The larger deletion count is the smallest equal allowance that lets the runs match.

For example, if A has counts `[2, 1]` and B has `[1, 2]`, both can become `[1, 1]` by losing one record each. The distance is 1. Adding the two losses would incorrectly give 2. At zero loss, ambiguity simply means identical retained vectors.

For the featured pair, focus on `queue/lease` and `worker/started`. All other counts match.

| Evidence kept | A | B | Distance | At loss 0 | At loss 1 |
| --- | --- | --- | ---: | --- | --- |
| Both events | [2, 2] | [1, 1] | 2 | Distinct | Distinct |
| Lease only | [2] | [1] | 1 | Distinct | Can match |
| Neither | [] | [] | 0 | Can match | Can match |

The loss setting is a worst-case scenario. It supplies no estimate of how often real telemetry is dropped.

### B. Find new ambiguities

Let `B` be the set of ambiguous run pairs before the change and `C` the set after. A pair is identified by its two run paths. In the starter, the baseline keeps every event. Since deleting event types cannot increase distance, every pair in `B` is also in `C`. The regression set is `C - B`.

For N runs with label counts n₁, n₂, … the number of comparisons is `N(N−1)/2 − Σ nᵢ(nᵢ−1)/2`. Here each of twelve labels has one run, so there are 66 comparisons. Eleven are healthy-versus-failure comparisons. The remaining 55 compare different failures. With repeated captures, the numbers count run pairs, not unique incident categories.

### C. Compute the least expensive repair

1. Gather dropped event types whose counts differ on at least one newly ambiguous pair.
2. Enumerate subsets, including the empty set. Add each subset to the retained keys.
3. A patch is feasible if every new pair has distance strictly greater than the loss allowance.
4. Rank feasible patches by total added bytes, then number of event types, then the alphabetical tuple of event names. This makes ties reproducible.
5. Return the best set in `retain` and remove it from the candidate's drop list. Recheck the result against the same baseline.

At zero loss, each event covers the pairs for which its counts differ. This is a weighted set-cover problem. At positive loss, one difference may be insufficient. Several restored events may have to contribute on the same side of a pair. The exact distance check handles this case.

**Cost model.** Each record is serialized as compact UTF-8 JSON with sorted keys and no separator whitespace. Costs are summed per type across all files. Resource and scope wrappers, transport, batching, compression, retention and vendor pricing are excluded. This is the minimum add-back cost for this fixed proposal and corpus. It does not optimize arbitrary alternative logging designs.

**Scaling.** With P eligible pairs and K event keys, a complete pair scan costs O(P × K). For G regressions and M useful removed types, exhaustive repair can cost O(2^M × G × K) after the scan. The current code stores the pairs and caps M at 18, so it can consider up to 262,144 subsets. Exceeding the cap exits 2. Never turn an unresolved search into a pass. A future version can still report the discovered regressions when repair times out. Clearly label approximate repairs.

### D. Reproduce the benchmark

| Policy | Kept types | Bytes retained | Bytes removed | Pairs distinct at loss 0 | New ambiguous pairs at loss 1 vs all events |
| --- | ---: | ---: | ---: | ---: | ---: |
| Keep all | 11 | 5,528 | 0 | 65 / 66 | 0 |
| Proposal | 5 | 2,524 | 3,004 | 63 / 66 | 17 |
| Proposal plus lease | 6 | 3,004 | 2,524 | 65 / 66 | 12 |

Adding the lease costs 480 B. The repaired policy removes `2,524 ÷ 5,528 ≈ 45.7%` of the full record bytes. The proposal initially removes `3,004 ÷ 5,528 ≈ 54.3%`. If the current five-drop policy is the baseline, moving to the proposal at loss 1 introduces **five** new ambiguous pairs. Comparing the same proposal against the full event set at loss 1 introduces **seventeen**. Always name the baseline.

## 6. First coding session | Compare two policies

**Issue 1.** Give reviewers a comparison between the policy already deployed and the one proposed in a branch. The current command always uses complete evidence as its baseline. That can blame a new pull request for ambiguity a team already accepted.

### The command to implement

These commands describe the target. The supplied starter has no `--base` flag yet.

```bash
python3 tracegap.py cases proposed.json --base policy.json --summary review.md
python3 tracegap.py cases proposed.json --base examples/alternate.json
python3 tracegap.py cases policy.json --base proposed.json
python3 verify_start.py --milestone-1
```

The positional policy is always the candidate. The optional `--base PATH` selects another drop list applied to the **same unfiltered runs**. When omitted, preserve the current CLI, output and behavior. Do not replay the candidate on top of already filtered baseline data. That would lose evidence reintroduced by the candidate.

### The counterexample that justifies the feature

At zero loss, try `examples/alternate.json` as the baseline. It drops `db/outbox` and `relay/loaded`. The proposal drops six types and brings back `db/outbox`. Each policy leaves three pairs ambiguous.

| Pair | Baseline | Proposal | Classification |
| --- | --- | --- | --- |
| Provider busy / provider down | Ambiguous | Ambiguous | Persistent |
| Outbox duplicated / publish retried | Ambiguous | Distinct | Resolved |
| Missing outbox / paused relay | Ambiguous | Distinct | Resolved |
| Queue redelivery / send retry | Distinct | Ambiguous | New |
| Queue stalled / render failed | Distinct | Ambiguous | New |

Totals alone say 3 → 3. **Fail this change.** Two known distinctions disappeared even though two others were gained. This is the best short demonstration of the feature.

### Implementation contract

- Extract a shared `read_policy(path)` for both inputs. Preserve the starter validation and exit 2 for malformed policies, negative loss, unreadable files and unknown keys. Avoid treating a missing baseline as an empty policy.
- Keep `audit(samples, drop, loss=0)` compatible. Add a keyword-only baseline parameter or a separate `compare` function. Compute the full event vocabulary once. Compute each policy's kept set independently.
- Compare each eligible pair twice using the same loss allowance. Collect `B` and `C` as sets of canonical two-path tuples. Sort deterministically when serializing. Avoid subtracting counts.
- With `--base`, report **all** baseline ambiguities in `base_blind_pairs` and **all** candidate ambiguities in `candidate_blind_pairs`. Both are lists of two-path arrays. Add `persistent_blind_pairs = B & C` and `resolved_blind_pairs = B - C` as sorted lists in the same format.
- Keep `new_blind_pairs` as the existing list of evidence objects, now for `C - B`. Compute `common_counts` on candidate-kept keys. For `removed_differences`, use differing keys visible in the baseline and removed by the candidate. Keep the original counts for both sides.
- Permit add-back only from `candidate_drop - baseline_drop`. This avoids reintroducing types that both policies deliberately excluded. Retain candidate additions. Recompute the minimum-cost repair for the newly ambiguous pairs only. Restoring every newly removed key is always feasible under pure drop-list semantics since it preserves at least the baseline evidence.
- Keep the current tie-breaks, search cap, cost model and output fields. With no new ambiguity return an empty `retain`, zero extra bytes and the candidate unchanged apart from sorting and deduplication.
- Exit 1 if any new pair exists. Exit 0 for no new pairs, including pure improvements. Exit 2 for an input or computation error. Update the Markdown summary to say which baseline was used and separate new, persistent and resolved counts. Preserve the append behavior.
- Add tests for invalid baselines, repeated labels, correct evidence, deterministic ordering, tie-breaking and repairs. Keep `examples/comparison-targets.json` fixed. The helper key `new_pairs` in that file holds the expected paths extracted from `new_blind_pairs`. No extra CLI field called `new_pairs` is required.

### Definition of done

Run `python3 verify_start.py` and `python3 verify_start.py --milestone-1`. The optional command intentionally reports the missing feature on the untouched starter. After implementation it checks nine comparisons and runs each suggested repair a second time against its original baseline.

| Baseline → candidate | Loss | New | Resolved | Persistent | Repair cost | Exit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Full → proposal | 0 | 2 | 0 | 1 | 480 B | 1 |
| Current → proposal | 0 | 2 | 0 | 1 | 480 B | 1 |
| Proposal → current | 0 | 0 | 2 | 1 | 0 B | 0 |
| Proposal → proposal | 0 | 0 | 0 | 3 | 0 B | 0 |
| Alternate → proposal | 0 | 2 | 2 | 1 | 480 B | 1 |
| Proposal → alternate | 0 | 2 | 2 | 1 | 492 B | 1 |
| Current → proposal | 1 | 5 | 0 | 13 | 480 B | 1 |
| Full → proposal | 1 | 17 | 0 | 1 | 3,004 B | 1 |
| Current → current | 1 | 0 | 0 | 13 | 0 B | 0 |

Here **current** means `policy.json` and **proposal** means `proposed.json`. For the reverse alternate comparison, restoring `db/outbox` costs 492 B. Keep the counterexample in the README. Complete this milestone in Python before introducing any new infrastructure.

## 7. From local command to pull request

**Today.** The example workflow checks out one revision, runs the tests and checks `policy.json` against full fixtures. Its Markdown goes to the GitHub Actions job summary. It does not automatically retrieve a previous policy, post a comment or configure a merge requirement.

**Next.** Implement a second milestone after the CLI passes section 6.

1. Keep a versioned, reviewed fixture set. Record its digest and the normalization rules used. Use the same input for both evaluations. Changes to the scenario library should be reviewable separately from policy changes.
2. Obtain the known baseline policy for the target revision and the proposed policy for the pull request. Record both revision identifiers. Make the comparison target explicit if the workflow evaluates a merge result. Treat missing or invalid baseline data as a configuration error unless the team explicitly supplies a first-run baseline.
3. Invoke the two-policy command and attach a short Markdown job summary. Preserve the command's exit status when saving output. An invalid analysis must be visibly different from a discovered regression.
4. Show the top five pairs with shared counts, the first missing differences, the recommended event keys and the aggregate byte impact. Retain machine-readable results for reproducibility. Exclude raw message bodies and private telemetry from public artifacts.
5. Demonstrate one failing branch, a one-key fix and the following passing check. Start with read-only repository access and the existing summary. A separate publishing integration can come later if maintainers actually want comments.

**Suggested review copy**

> Two incident pairs lose their distinguishing evidence. In the ticket example, queue redelivery and a client retry both leave two mail attempts and two delivered passes. The queue claimed the job twice in the first run and once in the second. Keep `queue/lease`. It adds 480 record bytes across twelve runs and restores both distinctions at zero loss. One existing ambiguity remains.

A successful job does not prove a system is diagnosable. A failed job does not establish that an incident will occur. It demonstrates that a specific answer would no longer be recoverable from the selected counts on these runs.

## 8. Real integration plan

The diagram shows the **planned** architecture. The starter performs the two evaluations in memory with one full baseline and one drop list. The two-policy milestone makes both sides configurable.

```mermaid
flowchart TD
    A["Labelled capture set"] --> B["Replay identical inputs"]
    B --> C["Baseline policy"]
    B --> D["Candidate policy"]
    C --> E["Align runs and count events"]
    D --> E
    E --> F["Compare ambiguous pairs"]
    F --> G{"New ambiguity?"}
    G -->|Yes| H["Find and verify a repair"]
    G -->|No| I["Summarize remaining gaps"]
    H --> J["CI result and evidence"]
    I --> J
```

### Build a small real workflow first

Use a local queue, one worker process and a local HTTP delivery stub. A simple Python worker and a broker you already know are sufficient. Keep delivery state durable within each trial. Use synthetic tickets and no real recipients.

- In the control run, enqueue one job, send once, commit once and acknowledge the job.
- In the redelivery run, let the first worker finish sending and stop before acknowledging the job. Require the broker to offer that same job again. Verify two claims and two committed deliveries.
- In the retry run, have the stub commit the first request and close the response before the client receives confirmation. Allow one client retry inside the same claim. Verify one claim and two committed deliveries.
- Record a separate manifest of intended scenario, observed outcome, run ID, input size, start and end conditions, application revision and collector version. Keep those identifiers out of the evidence vector.
- Add a control with idempotent delivery. Verify duplicate requests can occur while only one delivery is committed. This tests the application fix. TraceGap's role is preserving diagnostic evidence.

### Introduce the OpenTelemetry Collector

Pin a tested Collector distribution and version. Begin with named log events and deterministic whole-type filters. Keep one unfiltered capture of each labelled run. Replay identical batches through baseline and candidate pipelines. Save the outputs separately and use the manifest to align `(scenario, run)` on both sides.

Ensure every configured receiver, processor and exporter is enabled in the intended logs pipeline. For the current file reader, choose uncompressed newline-delimited OTLP JSON and check a sample record against section 4. If a source lacks event names, define a small reviewed mapping of stable log templates. Report unmapped records. Avoid accidentally deriving the scenario from fault-injection metadata.

Validate the complete input manifest before scoring. Use a controlled flush and a completion marker outside the feature vector. If the pipeline intentionally drops every event in a run, represent that run with a verified zero vector. If an export never completes, mark it inconclusive. Never silently remove unmatched runs from the denominator.

**Boundary for automatic fixes.** Whole-type removal permits exact add-back suggestions. A Collector rule that filters individual records, rewrites names, samples randomly or changes nested attributes can break that assumption. For such pipelines, report observed differences and withhold a guaranteed patch until a candidate change has been replayed and verified. A single pair of observed outputs is insufficient to infer every rule's effect.

### Benchmark on a second system

Use the OpenTelemetry Demo after the small workflow is stable. Compare `kafkaConsumerDead` with `kafkaQueueProblems` under matched orders. The first removes an active consumer. The second slows consumption and also sends extra messages. Both can build backlog. Document the multiple effects of the second flag. Establish that the baseline has useful event names before testing a filter. If it cannot distinguish these runs, publish that limitation or instrument the missing observation and repeat.

### Recommended technology choices

| Layer | Start with | When to expand |
| --- | --- | --- |
| Analyzer | Existing Python standard library and automated tests | Profile representative datasets before rewriting hot loops in Go or Rust. |
| Inputs | Versioned JSONL fixtures and JSON policies | Add a Collector replay adapter once both policy paths work. |
| Simulation | In-memory SQLite | Add separate worker, broker and delivery stub when testing real retries. |
| Review | CLI JSON and Markdown summary | Add a reusable GitHub Action after one repository demonstrates the workflow. |
| Exploration | Existing offline HTML | Build a generic report when multiple teams need their own datasets. |
| Search | Exact subset enumeration | Add pruning or an integer solver only when the 18-candidate limit is a real constraint. |
| Storage | Local files | Introduce a shared store if historical comparisons justify it. |
| AI | Optional after deterministic evidence exists | An assistant may explain a witness. Keep CI decisions reproducible without a model. |

## 9. Evaluate the project honestly

The current experiment contains one deterministic example per scenario. It proves the calculation works on those examples. It cannot establish how frequently the failures occur, how many engineers would diagnose them or how much a company would save. A single unrelated heartbeat can make two count vectors different without adding useful information.

**Proposed experiment.** Begin with three conditions and ten separate captures per condition under matched load. Reserve a second batch of new runs for evaluation after selecting a policy. Change one load factor in a separate stress test. Keep retries bounded. Publish the run manifest, incident labels, actual outcome checks, filter definitions, software revisions, loss values, hardware and timing method. These are design targets, not measured results.

| Question | Measurement |
| --- | --- |
| Did a change destroy evidence? | List the exact new, persistent and resolved run pairs. Also group by scenario pair. |
| How much evidence was lost? | Divide new ambiguous pairs by previously distinguishable pairs. If that denominator is zero, report insufficient baseline coverage. |
| How much data remains? | Report retained and removed compact record bytes. Measure actual wire bytes separately if needed. |
| Was the repair effective? | Fit on development runs. Replay the same policy without retuning on the held-out batch. Separate failed repairs from existing gaps. |
| Does the tool cry wolf? | Test identical policies, harmless reordering and controlled changes that preserve meaningful diagnostic signals. Count false alarms against an independently defined expectation. |
| Is it robust? | Repeat at loss 0 and 1. Test different workloads separately. Do not interpret a loss budget as a probability. |
| Is it practical in CI? | Measure wall time, peak memory, pairs, useful candidate count and repair-search time. Include cold and repeated runs. |
| Can a person use the evidence? | Let a teammate inspect filtered counts without seeing the fault label. Ask what to investigate and which evidence supports the choice. Repeat after repair. |

At zero loss in the demo, the proposal loses 2 of the 65 previously distinguishable pairs, about 3.08%. The repair restores both. Those 66 comparisons share runs, so they are not 66 independent real incidents.

### Tests worth adding after the first issue

- Renaming files changes display paths only. Changing timestamps, IDs or payload text leaves the counts unchanged. Duplicating a single event changes a count.
- Duplicate drop keys have no effect. A policy containing an unknown key fails loudly. A complete drop list produces empty observations.
- Repeated runs from the same label never become comparison pairs. Every eligible pair appears only once.
- An empty or unmatched capture fails collection validation. An explicitly verified silent run contributes a zero vector.
- Dropping more event types cannot improve distance for the same two runs. Increasing the allowed loss cannot shrink the absolute set of ambiguous pairs for a fixed policy. The **new** set may shrink when the baseline also becomes ambiguous.
- At equal cost, prefer fewer keys and then lexical order. Check non-ASCII payload byte costs. Confirm that every reported repair passes a second audit against the same baseline.
- Handle 18 versus 19 useful removed keys explicitly. Keep search failures distinct from successful checks.

### Troubleshooting

| Symptom | First thing to check |
| --- | --- |
| HTML says two new pairs but CI passes | The demo defaults to `proposed.json`. The workflow checks `policy.json`. |
| An analyst expects zero ambiguous pairs after repair | The provider statuses are missing from the evidence. One pair was ambiguous before the change. |
| The command returns 1 with valid JSON | A regression was found. Inspect `new_blind_pairs` and `retain`. |
| The command returns 2 | Check file paths, service names, event keys, loss value and search cap. |
| A real export has no `eventName` | Add named instrumentation or a reviewed deterministic mapping before analysis. |
| One missing record changes the recommendation | A 2-versus-1 count can become 1-versus-1 after one deletion. |
| A new scenario breaks the HTML generator | Keep custom datasets separate. The template is tied to exactly twelve ticket scenarios. |
| Every repeated run appears unique | Remove unstable names and unrelated traffic. Match workload and capture windows. |

## 10. Six-week build plan

| Week | Deliverable | Demonstrable finish |
| --- | --- | --- |
| 1 | Two-policy comparison | The default checks and all nine additional cases pass. Explain the 3 → 3 counterexample. |
| 2 | Pull-request integration | Reproduce a failed check, a precise recommendation and a passing follow-up with a pinned baseline. |
| 3 | Separate local processes | Reproduce the two duplicate-delivery paths with real acknowledgments and lost replies. Verify outcomes independently. |
| 4 | Collector replay | Align saved runs across two deterministic filters. The CLI and Collector agree on supported rules. |
| 5 | Second workload and repeat trials | Report held-out results, ambiguous cases, input quality failures and runtime. |
| 6 | Release candidate | A clean checkout reproduces the demo. Prepare a short recording, architecture note, known limitations and a public-ready benchmark. |

**What to show an interviewer in 90 seconds.** Start with one registration and two passes. Ask where they would investigate. Reveal the identical five counts. Restore the lease to show two claims versus one. Next, compare the two policies where the total stays three but the affected incidents change. Finally, allow one missing log and explain why a single count may be insufficient. End with the 429/503 case that the system cannot currently resolve.

**Scope for a first release.** One team can provide labelled runs and two supported policies, run a deterministic check locally and in CI, see the concrete shared observation, apply a proposed repair and reproduce the result. General source-code analysis, raw production data ingestion, a hosted dashboard and autonomous remediation can wait.

## 11. Fresh-session request

Attach the entire archive to a new coding session or open the extracted project directory with a coding assistant. Copy the following message.

> I am building TraceGap, a developer tool that catches logging changes which make distinct, previously distinguishable incident runs look identical. I want to understand the engineering as we build it. Read TraceGap-Handoff.md and the supplied source. Treat the existing Python CLI as the reference implementation. Extract the archive into a new directory if necessary and work from the folder containing tracegap.py. Run python3 verify_start.py before making changes.
>
> Implement the first issue in section 6 now. Add an optional --base policy path. Apply both policies independently to the same full labelled runs, compare pair identities, report new, persistent and resolved ambiguities, and return an exact minimum-byte repair using only newly dropped keys. Preserve legacy behavior without --base. Keep the current loss semantics, deterministic ordering, exit codes and Markdown summary support. Use the existing standard-library Python stack.
>
> Add focused unit tests and update the README. Keep the input fixtures, reference outputs and acceptance targets unchanged. Run python3 verify_start.py and python3 verify_start.py --milestone-1. Show me the equal-totals counterexample, the changed files, test outcomes and any remaining limitations. Explain how I can reproduce the result. Keep this session focused on the comparison engine. Leave external deployment and publishing for later.

If only this document is available, give the new session the source archive before asking it to modify the starter. The HTML alone contains a browser demo and the example counts, while the archive also contains the Python source, raw examples and tests.

## 12. Technical references

The bundled code and captured outputs define the starter's behavior. Use these external references for the later integrations. Verify the configuration against the distribution and release you choose.

- [OpenTelemetry logs data model](https://opentelemetry.io/docs/specs/otel/logs/data-model/) for event names and attributes.
- [Collector configuration](https://opentelemetry.io/docs/collector/configuration/) for enabling the logs pipeline.
- [Collector filter processor](https://pkg.go.dev/github.com/open-telemetry/opentelemetry-collector-contrib/processor/filterprocessor) and [file exporter](https://pkg.go.dev/github.com/open-telemetry/opentelemetry-collector-contrib/exporter/fileexporter) for filtering and capture formats.
- [OpenTelemetry Demo feature flags](https://opentelemetry.io/docs/demo/feature-flags/) for the second workload.
- [GitHub Actions workflow commands](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands) for job summaries.
- [Log20](https://www.eecg.toronto.edu/~stumm/Zhao-SOSP17.html) and [Tracetest](https://github.com/kubeshop/tracetest/blob/main/docs/docs/concepts/tests.mdx) for background on diagnostic log placement and trace assertions. Present the project as a specific engineering workflow. Avoid claims of being first worldwide.

