"""Conformance run: the same records through TellGap and through the pinned Collector.

    python3 -I conformance/run.py --out <directory> [--image <collector image>]

Needs Docker (on this machine: inside WSL) and nothing beyond the standard
library. For every case in ``cases.py`` the run

1. writes a Collector configuration from the policy (``translate.py``),
2. starts the pinned Collector with it and a sink that receives what it exports,
3. posts the records to the Collector, then waits for the export to go quiet,
4. applies the same policy with TellGap, and
5. compares the two outputs record by record: which spans survive, and with
   which attributes.

It writes ``report.json``, ``report.md`` and every configuration and Collector
log to ``--out``. It exits 0 only if every case of the verified subset agrees.
"""
from __future__ import annotations

import argparse
import gzip
import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.path.insert(0, str(HERE))

import cases as case_book  # noqa: E402
import translate  # noqa: E402
from tellgap.documents import dump_json  # noqa: E402
from tellgap.ingest import parse_export  # noqa: E402
from tellgap.model import Span  # noqa: E402
from tellgap.policy import apply, load_policy  # noqa: E402

#: Pinned by digest, not only by tag: a tag can be moved.
IMAGE = (
    "ghcr.io/open-telemetry/opentelemetry-collector-releases/opentelemetry-collector-contrib:0.167.0"
    "@sha256:f563e1c93442c64c14b6922c9ec92ef611b74af509987e17014e685d64f2b8d0"
)
CONTAINER = "tellgap-conformance"
COLLECTOR_PORT = 14317
SINK_PORT = 14318
QUIET_SECONDS = 2.5


class Sink(BaseHTTPRequestHandler):
    """Receives what the Collector exports. One shared list, reset before each run."""

    bodies: list[bytes] = []
    last_receipt: float = 0.0
    protocol_version = "HTTP/1.1"

    def _read_body(self) -> bytes:
        if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
            chunks = []
            while True:
                size = int(self.rfile.readline(65536).strip().split(b";")[0], 16)
                if size == 0:
                    while self.rfile.readline(65536) not in (b"\r\n", b"\n", b""):
                        pass
                    body = b"".join(chunks)
                    break
                chunks.append(self.rfile.read(size))
                self.rfile.read(2)
        else:
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if (self.headers.get("Content-Encoding") or "").lower() == "gzip":
            body = gzip.decompress(body)
        return body

    def do_POST(self) -> None:  # noqa: N802
        try:
            Sink.bodies.append(self._read_body())
            Sink.last_receipt = time.time()
            payload, code = b'{"partialSuccess":{}}', 200
        except Exception as exc:  # noqa: BLE001
            payload, code = json.dumps({"error": repr(exc)}).encode("utf-8"), 500
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args) -> None:
        pass


def docker(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, check=check)


def post(url: str, document: dict, timeout: float = 10.0) -> int:
    request = urllib.request.Request(
        url, data=json.dumps(document).encode("utf-8"), headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


def compare(expected: list[Span], actual: list[Span], labels: dict) -> dict:
    want = {(s.trace_id, s.span_id): s for s in expected}
    seen: dict[tuple[str, str], Span] = {}
    duplicates = 0
    for span in actual:
        if (span.trace_id, span.span_id) in seen:
            duplicates += 1
        seen[(span.trace_id, span.span_id)] = span
    missing = sorted(want.keys() - seen.keys())
    extra = sorted(seen.keys() - want.keys())
    attributes = [
        {"record": labels[key], "tellgap": [list(pair) for pair in want[key].attributes], "collector": [list(pair) for pair in seen[key].attributes]}
        for key in sorted(want.keys() & seen.keys())
        if want[key].attributes != seen[key].attributes
    ]
    return {
        "kept_by_tellgap": len(want),
        "kept_by_collector": len(seen),
        "duplicates_from_collector": duplicates,
        "kept_by_tellgap_only": [labels[key] for key in missing],
        "kept_by_collector_only": [labels.get(key, f"{key[0]}/{key[1]}") for key in extra],
        "attribute_mismatches": attributes,
        "agreement": not missing and not extra and not attributes and not duplicates,
    }


def run_case(case: dict, policy, records: list[dict], out: Path, image: str, error_mode: str) -> dict:
    slug = f"{case['id']}.{error_mode}"
    Sink.bodies, Sink.last_receipt = [], 0.0
    input_spans = [span for export in records for span in parse_export(export)]
    labels = {(s.trace_id, s.span_id): f"{s.service}/{s.name}" for s in input_spans}
    config = out / f"{slug}.collector.yml"
    processors = (
        [{"name": "filter/raw", "kind": "filter", "error_mode": error_mode, "statements": case["raw_conditions"]}]
        if case.get("raw_conditions")
        else translate.processors(policy, error_mode)
    )
    config.write_text(translate.config_text(processors, SINK_PORT), encoding="utf-8")
    docker(
        # No --rm: a Collector that rejects its configuration exits at once, and its
        # log is the only account of why. The container is removed after the log is kept.
        "run", "-d", "--name", CONTAINER,
        "-p", f"127.0.0.1:{COLLECTOR_PORT}:4318",
        "--add-host=host.docker.internal:host-gateway",
        "-v", f"{config}:/etc/otelcol/config.yaml:ro",
        image, "--config=/etc/otelcol/config.yaml",
    )
    posted, failures = 0, []
    try:
        url = f"http://127.0.0.1:{COLLECTOR_PORT}/v1/traces"
        deadline = time.time() + 30
        while True:
            try:
                if post(url, {"resourceSpans": []}) == 200:
                    break
            except (urllib.error.URLError, OSError):
                pass
            if time.time() > deadline:
                raise RuntimeError("the Collector did not accept connections within 30 s")
            time.sleep(0.25)
        for export in records:
            code = post(url, export)
            if code != 200:
                failures.append(code)
            else:
                posted += 1
        started = time.time()
        while time.time() - started < 30:
            quiet_for = time.time() - max(Sink.last_receipt, started)
            if quiet_for >= QUIET_SECONDS and len(Sink.bodies) > 0:
                break
            time.sleep(0.2)
    finally:
        # The log is kept even when the run fails: it is the only account of why.
        logs = docker("logs", CONTAINER, check=False)
        (out / f"{slug}.collector.log").write_text(logs.stdout + logs.stderr, encoding="utf-8")
        docker("stop", "-t", "10", CONTAINER, check=False)
        docker("rm", "-f", CONTAINER, check=False)
    time.sleep(1.5)  # a final batch may arrive while the Collector shuts down
    # What the Collector exported, as received: the evidence behind the comparison.
    (out / f"{slug}.bodies.jsonl").write_bytes(b"".join(body + bytes([10]) for body in Sink.bodies))
    exported = []
    for body in Sink.bodies:
        exported.extend(parse_export(json.loads(body)))
    failure_lines = [
        line
        for line in (logs.stdout + logs.stderr).splitlines()
        if "failed to eval condition" in line or "failed processing traces" in line
    ]
    result = compare(apply(policy, input_spans), exported, labels)
    error_lines = [line for line in (logs.stdout + logs.stderr).splitlines() if "\terror" in line or "level=ERROR" in line]
    result.update(
        case=case["id"],
        note=case["note"],
        verified=case["verified"],
        error_mode=error_mode,
        records_in=len(input_spans),
        exports_posted=posted,
        post_failures=failures,
        bodies_received=len(Sink.bodies),
        collector_error_lines=len(error_lines),
        # A condition that errors is logged at warn level under `ignore`, at error level under
        # `propagate`, and not at all under `silent`.
        collector_condition_failure_lines=len(failure_lines),
        collector_error_sample=[line.split("{")[0].strip()[:240] for line in (failure_lines or error_lines)[:3]],
        config=str(config.name),
        not_compared=bool(case.get("raw_conditions")),
    )
    return result


def real_cases(slice_dir: Path) -> list[dict]:
    """The three real-data policies, on the OpenTelemetry Demo capture set.

    ``slice_dir`` is the capture run's directory; every ``captures/*/e*.jsonl``
    line is one OTLP/JSON body as the Demo's Collector exported it.
    """
    records = [
        json.loads(line)
        for path in sorted((slice_dir / "captures").glob("*/e*.jsonl"))
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    drop = lambda rule_id, when: {"id": rule_id, "kind": "drop_spans", "when": when}  # noqa: E731
    payment = drop("drop-payment", {"service": ["payment"]})
    edge = [
        payment,
        drop("drop-frontend", {"service": ["frontend"]}),
        drop("drop-frontend-proxy", {"service": ["frontend-proxy"]}),
    ]
    note = f"OpenTelemetry Demo spans, {len(records)} exported bodies"
    return [
        {"id": "real_identity", "verified": True, "records": records, "policy": {"rules": []}, "note": note},
        {"id": "real_drop_payment", "verified": True, "records": records, "policy": {"rules": [payment]}, "note": note},
        {"id": "real_drop_payment_and_edge", "verified": True, "records": records, "policy": {"rules": edge}, "note": note},
    ]


def markdown(report: dict) -> str:
    lines = [
        "# Conformance report",
        "",
        f"Collector `{report['image']}` (`{report['image_id']}`), run {report['generated_utc']}.",
        "TellGap applies the policy; the Collector applies the configuration translated from it; the outputs are compared record by record.",
        "",
        "| Case | Error mode | Records in | Kept by TellGap | Kept by Collector | Collector errors | Agreement |",
        "|---|---|---:|---:|---:|---:|:---:|",
    ]
    for row in report["runs"]:
        flag = {"same": "yes", "differs": "**no**", "not compared": "not compared"}[row["agreement"]]
        lines.append(
            f"| `{row['case']}` | {row['error_mode']} | {row['records_in']} | {row['kept_by_tellgap']} | "
            f"{row['kept_by_collector']} | {row['collector_error_lines']} | {flag} |"
        )
    lines += ["", "Cases without `probe_` in their name make up the conformance-verified subset.", ""]
    for row in report["runs"]:
        if row["not_compared"]:
            sample = f", first: `{row['collector_error_sample'][0]}`" if row["collector_error_sample"] else ""
            lines += [
                f"- `{row['case']}` ({row['error_mode']}): the Collector kept {row['kept_by_collector']} of "
                f"{row['records_in']} records; {row['collector_condition_failure_lines']} line(s) about the "
                f"failed condition, {row['collector_error_lines']} at error level{sample}",
                "",
            ]
    shown = [row for row in report["runs"] if row["agreement"] == "differs" or (row.get("collector_error_lines") and not row["not_compared"])]
    if shown:
        lines += ["## Differences and Collector errors", ""]
        for row in shown:
            lines += [
                f"### `{row['case']}` ({row['error_mode']})",
                "",
                row["note"] + ".",
                "",
                f"- kept by TellGap only: {row['kept_by_tellgap_only'] or 'none'}",
                f"- kept by Collector only: {row['kept_by_collector_only'] or 'none'}",
                f"- attribute mismatches: {len(row['attribute_mismatches'])}",
            ]
            lines += [f"  - `{m['record']}`: TellGap `{m['tellgap']}`, Collector `{m['collector']}`" for m in row["attribute_mismatches"][:10]]
            lines.append(f"- Collector error lines: {row['collector_error_lines']}" + (f" (see `{row['config'].replace('.collector.yml', '.collector.log')}`)" if row["collector_error_lines"] else ""))
            lines.append("")
    lines += ["## What this run does not show", "", *report["limits"], ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run TellGap's policy evaluation against the pinned Collector.")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--image", default=IMAGE)
    parser.add_argument("--only", default="", help="comma-separated case ids")
    parser.add_argument("--demo-slice", type=Path, help="also run the real-data policies on this capture set")
    args = parser.parse_args(argv)
    out = args.out.resolve()  # Docker needs an absolute path to mount the configuration from
    out.mkdir(parents=True, exist_ok=True)
    try:
        if docker("image", "inspect", "--format", "{{.Id}}", args.image, check=False).returncode != 0:
            docker("pull", args.image)
        image_id = docker("image", "inspect", "--format", "{{.Id}}", args.image).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        print(f"the Collector image could not be obtained: {args.image} ({exc})", file=sys.stderr)
        return 2
    gateway = docker("network", "inspect", "bridge", "--format", "{{(index .IPAM.Config 0).Gateway}}").stdout.strip()
    server = ThreadingHTTPServer((gateway, SINK_PORT), Sink)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()
    runs = []
    wanted = [name for name in args.only.split(",") if name]
    book = case_book.cases() + (real_cases(args.demo_slice) if args.demo_slice else [])
    for case in book:
        if wanted and case["id"] not in wanted:
            continue
        for error_mode in case.get("error_modes", ["ignore"]):
            result = run_case(case, load_policy(case["policy"]), case["records"], out, args.image, error_mode)
            result["agreement"] = "not compared" if result["not_compared"] else "same" if result["agreement"] else "differs"
            runs.append(result)
            print(f"{case['id']}.{error_mode}: {result['agreement']} (kept {result['kept_by_tellgap']} vs {result['kept_by_collector']}, collector errors {result['collector_error_lines']})", flush=True)
    server.shutdown()
    report = {
        "image": args.image,
        "image_id": image_id,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "runs": runs,
        "limits": [
            "- It covers this translation of the policy into Collector configuration, on this Collector version, on these records.",
            "- Attribute conditions are exercised with string values only.",
            "- The Collector ran with the OTLP receiver and one exporter; no other processor was in the pipeline but `batch`.",
            *(
                ["- Cases named `real_` ran on recorded OpenTelemetry Demo spans; every other case ran on generated toy records."]
                if any(row["case"].startswith("real_") for row in runs)
                else ["- Every case ran on generated toy records."]
            ),
        ],
    }
    verified = [row for row in runs if row["verified"]]
    report["verified_subset_size"] = len(verified)
    report["verified_subset_agrees"] = bool(verified) and all(row["agreement"] == "same" for row in verified)
    (out / "report.json").write_bytes(dump_json(report).encode("utf-8"))
    (out / "report.md").write_text(markdown(report), encoding="utf-8")
    print(f"verified subset: {sum(r['agreement'] == 'same' for r in verified)} of {len(verified)} agree")
    return 0 if report["verified_subset_agrees"] else 1


if __name__ == "__main__":
    sys.exit(main())
