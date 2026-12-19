# Conformance report

Collector `ghcr.io/open-telemetry/opentelemetry-collector-releases/opentelemetry-collector-contrib:0.167.0` (`sha256:f563e1c93442c64c14b6922c9ec92ef611b74af509987e17014e685d64f2b8d0`), run 2026-12-19T13:21:31+00:00.
TellGap applies the policy; the Collector applies the configuration translated from it; the outputs are compared record by record.

| Case | Error mode | Records in | Kept by TellGap | Kept by Collector | Collector errors | Agreement |
|---|---|---:|---:|---:|---:|:---:|
| `identity` | ignore | 63 | 63 | 63 | 0 | yes |
| `drop_by_service` | ignore | 63 | 35 | 35 | 0 | yes |
| `drop_by_name` | ignore | 63 | 57 | 57 | 0 | yes |
| `drop_by_name_list` | ignore | 63 | 43 | 43 | 0 | yes |
| `drop_by_kind` | ignore | 63 | 43 | 43 | 0 | yes |
| `drop_by_status` | ignore | 63 | 41 | 41 | 0 | yes |
| `drop_by_several_fields` | ignore | 63 | 57 | 57 | 0 | yes |
| `drop_by_several_fields` | silent | 63 | 57 | 57 | 0 | yes |
| `drop_by_several_fields` | propagate | 63 | 57 | 57 | 0 | yes |
| `drop_by_attribute` | ignore | 63 | 53 | 53 | 0 | yes |
| `drop_by_attribute_absent_on_some` | ignore | 63 | 61 | 61 | 0 | yes |
| `drop_everything` | ignore | 63 | 0 | 0 | 0 | yes |
| `drop_attribute` | ignore | 63 | 63 | 63 | 0 | yes |
| `drop_attribute_reads_itself` | ignore | 63 | 63 | 63 | 0 | yes |
| `mask_attribute` | ignore | 63 | 63 | 63 | 0 | yes |
| `mask_attribute_absent` | ignore | 63 | 63 | 63 | 0 | yes |
| `mask_then_drop` | ignore | 3 | 1 | 1 | 0 | yes |
| `drop_then_mask` | ignore | 3 | 3 | 3 | 0 | yes |
| `probe_typed_attribute` | ignore | 1 | 0 | 1 | 0 | **no** |
| `probe_typed_attribute` | silent | 1 | 0 | 1 | 0 | **no** |
| `probe_typed_attribute` | propagate | 1 | 0 | 1 | 0 | **no** |
| `probe_erroring_condition` | ignore | 1 | 1 | 1 | 0 | not compared |
| `probe_erroring_condition` | silent | 1 | 1 | 1 | 0 | not compared |
| `probe_erroring_condition` | propagate | 1 | 1 | 0 | 1 | not compared |
| `real_identity` | ignore | 28733 | 28733 | 28733 | 0 | yes |
| `real_drop_payment` | ignore | 28733 | 28333 | 28333 | 0 | yes |
| `real_drop_payment_and_edge` | ignore | 28733 | 21233 | 21233 | 0 | yes |

Cases without `probe_` in their name make up the conformance-verified subset.

- `probe_erroring_condition` (ignore): the Collector kept 1 of 1 records; 1 line(s) about the failed condition, 0 at error level, first: `2026-12-19T13:20:18.967Z	warn	ottl@v1.6.0/parser.go:599	failed to eval condition`

- `probe_erroring_condition` (silent): the Collector kept 1 of 1 records; 0 line(s) about the failed condition, 0 at error level

- `probe_erroring_condition` (propagate): the Collector kept 0 of 1 records; 2 line(s) about the failed condition, 1 at error level, first: `2026-12-19T13:20:29.542Z	error	filterprocessor@v0.167.0/traces.go:110	failed processing traces`

## Differences and Collector errors

### `probe_typed_attribute` (ignore)

PROBE: the attribute is an integer. TellGap renders it as the string 1 and matches; the Collector compares typed values. Run under every error mode.

- kept by TellGap only: none
- kept by Collector only: ['payment/typed']
- attribute mismatches: 0
- Collector error lines: 0

### `probe_typed_attribute` (silent)

PROBE: the attribute is an integer. TellGap renders it as the string 1 and matches; the Collector compares typed values. Run under every error mode.

- kept by TellGap only: none
- kept by Collector only: ['payment/typed']
- attribute mismatches: 0
- Collector error lines: 0

### `probe_typed_attribute` (propagate)

PROBE: the attribute is an integer. TellGap renders it as the string 1 and matches; the Collector compares typed values. Run under every error mode.

- kept by TellGap only: none
- kept by Collector only: ['payment/typed']
- attribute mismatches: 0
- Collector error lines: 0

## What this run does not show

- It covers this translation of the policy into Collector configuration, on this Collector version, on these records.
- Attribute conditions are exercised with string values only.
- The Collector ran with the OTLP receiver and one exporter; no other processor was in the pipeline but `batch`.
- Cases named `real_` ran on recorded OpenTelemetry Demo spans; every other case ran on generated toy records.
