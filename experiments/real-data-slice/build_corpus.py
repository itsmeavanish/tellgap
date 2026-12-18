"""Build a TellGap corpus from the demo-slice capture run.

    python experiments/real-data-slice/build_corpus.py --slice <demo-slice directory> --out <corpus directory> [--with-warmup]

Every value written into a manifest is taken from the capture run's own records:
its manifests, its oracle and the capture files themselves. The script computes
the alignment (how many of the probe's checkouts are present as checkout traces)
and nothing else. How the corpus is analysed is the analysis configuration's
business, written next to it.

With ``--with-warmup`` the warm-up execution of each scenario is added as a
sixth capture. It holds three checkouts instead of twenty and its first checkout
carries first-use spans, so that corpus does not repeat.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from tellgap.documents import dump_json, load_document  # noqa: E402
from tellgap.ingest import read_otlp  # noqa: E402
from tellgap.observe import group_traces, load_selection, selects  # noqa: E402

SCENARIOS = ("healthy", "payment_failure", "payment_unreachable")
EXECUTIONS = ("e1", "e2", "e3", "e4", "e5")
CORPUS_ID = "otel-demo-checkout-slice"
WORKFLOW = "checkout"

#: A checkout trace is a trace holding the checkout service's PlaceOrder span.
SELECTION = {
    "type": "workflow",
    "workflow": [{"contains": {"service": ["checkout"], "name": ["oteldemo.CheckoutService/PlaceOrder"]}}],
}
ANALYSIS = {"scope": "trace", "selection": SELECTION, "representation": "K1", "required_repeats": 5}

SYMPTOM = {"healthy": "checkout_ok", "payment_failure": "checkout_failed", "payment_unreachable": "checkout_failed"}
ROOT_CAUSE = {"healthy": None, "payment_failure": "payment", "payment_unreachable": "payment"}
DEPENDENCY = {
    "healthy": None,
    "payment_failure": "payment",
    "payment_unreachable": "payment (checkout dials an unreachable address)",
}
VERIFIED_BY = (
    "observed, not assumed: the flagd OFREP value for the scenario's flag, and the "
    "feature_flag.evaluation event on every PlaceOrder span, agree with the label in every "
    "captured checkout trace (demo-slice analysis, NOTES.md section 6)"
)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checkout_traces(capture: Path) -> set[str]:
    """Trace ids in the capture that hold a PlaceOrder span."""
    selection = load_selection(SELECTION)
    return {
        trace_id
        for trace_id, spans in group_traces(read_otlp(capture)).items()
        if selects(tuple(spans), selection)
    }


def manifest(scenario: str, execution: str, capture: Path, oracle: dict, run: dict) -> dict:
    data = capture.read_bytes()
    issued = int(oracle["checkout_requests_issued"])
    present = checkout_traces(capture)
    aligned = sum(1 for checkout in oracle["checkouts"] if checkout["trace_id"] in present)
    succeeded = sum(1 for status, count in oracle["checkouts_by_status"].items() if str(status) == "200" for _ in range(count))
    return {
        "schema_version": "1.0",
        "identity": {
            "corpus_id": CORPUS_ID,
            "capture_id": f"{scenario}-{execution}",
            "scenario_id": scenario,
            "failure_class": scenario,
            "role": "healthy" if scenario == "healthy" else "fault",
        },
        "workflow": {"name": WORKFLOW, "symptom": SYMPTOM[scenario]},
        "provenance": {
            "source": "controlled_experiment",
            "application_version": f"opentelemetry-demo {run['demo']['commit']}",
            "collector_version": "0.167.0 (opentelemetry-collector-contrib)",
            "collector_config_digest": run["collector_config"]["sha256"],
            "fault_configuration_digest": run["flag_file"]["sha256"],
            "workload_digest": digest(Path(oracle["_path"]).read_bytes()),
            "probe_version": oracle["probe_version"],
        },
        "ground_truth": {
            "verified_by": VERIFIED_BY,
            "root_cause_component": ROOT_CAUSE[scenario],
            "affected_dependency": DEPENDENCY[scenario],
            "outcomes": {"attempted": issued, "succeeded": succeeded, "failed": issued - succeeded},
        },
        "capture": {
            "format": "otlp_json",
            "path": "spans.jsonl",
            "sha256": digest(data),
            "window": {"start": oracle["started_utc"], "end": oracle["ended_utc"]},
        },
        "quality": {
            "expected_operations": issued,
            "aligned_operations": aligned,
            "capture_complete": aligned == issued,
        },
        # Open-source demo, scripted traffic, user ids made up by the probe: no personal data.
        "sensitivity": {"classification": "public"},
    }


def build(slice_dir: Path, out: Path, *, with_warmup: bool) -> Path:
    slice_dir, out = Path(slice_dir), Path(out)
    if out.exists():
        shutil.rmtree(out)
    directories = []
    for scenario in SCENARIOS:
        run = load_document(slice_dir / "manifests" / scenario / "e1.json")
        executions = list(EXECUTIONS) + (["warmup"] if with_warmup else [])
        for execution in executions:
            source = slice_dir / "captures" / scenario / f"{execution}.jsonl"
            directory = out / scenario / execution
            directory.mkdir(parents=True)
            shutil.copyfile(source, directory / "spans.jsonl")
            oracle = dict(load_document(slice_dir / "oracle" / scenario / f"{execution}.json"))
            oracle["_path"] = str(slice_dir / "oracle" / scenario / f"{execution}.json")
            entry = manifest(scenario, execution, directory / "spans.jsonl", oracle, run)
            if execution in EXECUTIONS:
                recorded = load_document(slice_dir / "manifests" / scenario / f"{execution}.json")["capture"]["sha256"]
                assert entry["capture"]["sha256"] == recorded, f"{scenario}/{execution}: capture digest differs from the run's manifest"
            (directory / "manifest.json").write_bytes(dump_json(entry).encode("utf-8"))
            directories.append(f"{scenario}/{execution}")
    analysis = dict(ANALYSIS, required_repeats=5)
    (out / "corpus.json").write_bytes(dump_json({"corpus_id": CORPUS_ID, "captures": directories}).encode("utf-8"))
    (out / "analysis.json").write_bytes(dump_json(analysis).encode("utf-8"))
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build a TellGap corpus from the demo-slice capture run.")
    parser.add_argument("--slice", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--with-warmup", action="store_true")
    args = parser.parse_args(argv)
    out = build(args.slice, args.out, with_warmup=args.with_warmup)
    index = json.loads((out / "corpus.json").read_text(encoding="utf-8"))
    print(f"{out}: {len(index['captures'])} captures")
    return 0


if __name__ == "__main__":
    sys.exit(main())
