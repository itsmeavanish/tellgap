"""Measured figures for TellGap's own cost.

Two of the benchmark families from ``docs/design.md`` section 17 are measured here:
performance (corpus scale, repair search) and repeatability. Correctness is the
test suite. Conformance and calibration are not measured by this script.

    python benchmarks/run.py                              # scales 100, 1000, 5000; 5 runs each
    python benchmarks/run.py --scales 100 --runs 3        # quick look
    python benchmarks/run.py --json results.json

Every corpus is synthetic. The numbers say how TellGap scales on the machine that
ran this; they are not evidence about what real workloads cost.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import statistics
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tellgap import __version__  # noqa: E402
from tellgap.analysis import Analysis, load_analysis  # noqa: E402
from tellgap.cli import evaluate  # noqa: E402
from tellgap.compare import Engine  # noqa: E402
from tellgap.corpus import Capture, Corpus, load_corpus  # noqa: E402
from tellgap.documents import load_document  # noqa: E402
from tellgap.fixtures.toy_checkout import POLICIES, write_corpus  # noqa: E402
from tellgap.model import Span  # noqa: E402
from tellgap.observe import Selection  # noqa: E402
from tellgap.policy import Policy, load_policy  # noqa: E402
from tellgap.repair import MAX_EVALUATIONS, Repairer  # noqa: E402
from tellgap.report import to_json  # noqa: E402

DEFAULT = Analysis("trace", Selection("workflow", (), (), None), "K1", 1)


def environment() -> dict:
    return {
        "tellgap": __version__,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "processor": platform.processor() or os.environ.get("PROCESSOR_IDENTIFIER", "unknown"),
        "logical_cpus": os.cpu_count(),
    }


def spread(values: list[float]) -> dict:
    return {
        "median": round(statistics.median(values), 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
        "runs": len(values),
    }


def measure_scale(checkouts: int, runs: int, workspace: Path) -> dict:
    """Load and compare the toy corpus grown to ``checkouts`` traces per capture."""
    root = workspace / f"scale-{checkouts}"
    write_corpus(root, checkouts=checkouts)
    telemetry = list(root.rglob("spans.json"))
    baseline = load_policy(POLICIES["baseline.json"])
    candidate = load_policy(POLICIES["drop-provider-call.json"])
    loads, checks, peaks, digests = [], [], [], []
    spans = exit_code = 0
    for _ in range(runs):
        tracemalloc.start()
        started = time.perf_counter()
        corpus = load_corpus(root)
        loaded = time.perf_counter()
        analysis = load_analysis(load_document(root / "analysis.json"))
        result = evaluate("check", corpus, analysis, baseline, candidate, repair=False)
        finished = time.perf_counter()
        peaks.append(tracemalloc.get_traced_memory()[1])
        tracemalloc.stop()
        loads.append(loaded - started)
        checks.append(finished - loaded)
        digests.append(hashlib.sha256(to_json(result).encode("utf-8")).hexdigest())
        spans = sum(len(capture.spans) for capture in corpus.captures)
        exit_code = result["exit_code"]
    return {
        "checkouts_per_capture": checkouts,
        "captures": len(telemetry),
        "traces": 5 * checkouts,
        "spans": spans,
        "telemetry_mib": round(sum(path.stat().st_size for path in telemetry) / 2**20, 1),
        "load_seconds": spread(loads),
        "evaluate_seconds": spread(checks),
        "peak_python_memory_mib": round(max(peaks) / 2**20, 1),
        "exit_code": exit_code,
        "result_digest_identical": len(set(digests)) == 1,
    }


def deep_search(required: int, decoys: int) -> tuple[Corpus, Policy]:
    """A regression that only the last ``required`` units together can repair.

    Every trace carries the same ``decoys`` spans. Each of ``required`` left traces
    also carries one span no other trace has, and the candidate drops all of them.
    The two classes are apart again only when all ``required`` of those spans are
    back, and the search meets that subset last among the subsets of its size.
    """
    common = ["checkout"] + [f"decoy-{index}" for index in range(decoys)]

    def trace(trace_id: str, extra: tuple[str, ...] = ()) -> list[Span]:
        return [
            Span(trace_id, f"{index:016x}", "", "payment", name, "INTERNAL", "UNSET", ())
            for index, name in enumerate(common + list(extra))
        ]

    traces = {"left": [trace(f"left-{m}", (f"only-left-{m}",)) for m in range(required)], "right": [trace("right-0")]}
    rules = [{"id": f"drop-decoy-{k}", "kind": "drop_spans", "when": {"name": [f"decoy-{k}"]}} for k in range(decoys)]
    rules += [
        {"id": f"drop-only-left-{m}", "kind": "drop_spans", "when": {"name": [f"only-left-{m}"]}} for m in range(required)
    ]
    return in_memory_corpus(traces), load_policy({"rules": rules})


def in_memory_corpus(traces: dict[str, list[list[Span]]]) -> Corpus:
    def manifest(scenario: str, operations: int) -> dict:
        return {
            "schema_version": "1.0",
            "identity": {
                "corpus_id": "deep-search",
                "capture_id": scenario,
                "scenario_id": scenario,
                "failure_class": scenario,
                "role": "fault",
            },
            "workflow": {"name": "checkout", "symptom": "checkout_error"},
            "provenance": {"source": "synthetic"},
            "ground_truth": {
                "verified_by": "benchmark builder (constructed, not observed)",
                "outcomes": {"attempted": operations, "succeeded": 0, "failed": operations},
            },
            "capture": {"format": "otlp_json", "path": "spans.json", "sha256": None},
            "quality": {
                "expected_operations": operations,
                "aligned_operations": operations,
                "capture_complete": True,
            },
            "sensitivity": {"classification": "synthetic"},
        }

    captures = [
        Capture(
            scenario_id=scenario,
            capture_id=scenario,
            manifest=manifest(scenario, len(built)),
            spans=tuple(span for trace in built for span in trace),
            path=Path(scenario),
            digest=scenario,
            declared_digest=None,
        )
        for scenario, built in traces.items()
    ]
    return Corpus("deep-search", captures, Path("."))


def measure_deep_search(required: int, decoys: int) -> dict:
    built, candidate = deep_search(required, decoys)
    engine = Engine(built, DEFAULT)
    nothing = load_policy({"rules": []})
    outcome = {"units": required + decoys, "required_units": required}
    for name, budget in (("default_budget", MAX_EVALUATIONS), ("unbounded", 10**7)):
        search = Repairer(engine, nothing, candidate, "uniform", required + decoys, budget)
        started = time.perf_counter()
        report = search.run()
        seconds = time.perf_counter() - started
        outcome[name] = {
            "label": report["label"],
            "evaluations": search.evaluations,
            "seconds": round(seconds, 2),
            "evaluations_per_second": round(search.evaluations / seconds, 1) if seconds else None,
            "restored": len(report["restored"]),
        }
    return outcome


def markdown(results: dict) -> str:
    env = results["environment"]
    lines = [
        "# TellGap benchmark (measured)",
        "",
        f"tellgap {env['tellgap']} · Python {env['python']} · {env['platform']} · {env['processor']} · {env['logical_cpus']} logical CPUs",
        "",
        "Synthetic corpora from `tellgap.fixtures.toy_checkout`. Medians over the stated runs. Memory is the peak of "
        "Python's own allocations (`tracemalloc`), which excludes the interpreter itself.",
        "",
        "## Corpus scale",
        "",
        "| Traces | Spans | Telemetry | Load (s) | Evaluate (s) | Peak Python memory (MiB) | Exit | Identical results |",
        "|---:|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for row in results["scale"]:
        load, check = row["load_seconds"], row["evaluate_seconds"]
        lines.append(
            f"| {row['traces']:,} | {row['spans']:,} | {row['telemetry_mib']} MiB | "
            f"{load['median']} ({load['min']}–{load['max']}, n={load['runs']}) | "
            f"{check['median']} ({check['min']}–{check['max']}) | {row['peak_python_memory_mib']} | {row['exit_code']} | "
            f"{'yes' if row['result_digest_identical'] else '**no**'} |"
        )
    deep = results["deep_search"]
    lines += [
        "",
        "## Repair search",
        "",
        f"A regression that only {deep['required_units']} of {deep['units']} units, restored together, can repair. "
        "The search visits subsets from the smallest up, so it meets the answer last.",
        "",
        "| Budget | Label | Subsets evaluated | Time (s) | Evaluations/s | Rules restored |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for name, title in (("default_budget", f"default ({MAX_EVALUATIONS})"), ("unbounded", "none")):
        row = deep[name]
        lines.append(
            f"| {title} | {row['label']} | {row['evaluations']:,} | {row['seconds']} | "
            f"{row['evaluations_per_second']} | {row['restored']} |"
        )
    lines += [
        "",
        "## What this does not measure",
        "",
        "- Real workloads: the span shapes, attribute sizes and trace depths of a live system.",
        "- The Collector: TellGap evaluates its own policy representation offline; agreement with the pinned Collector is a separate conformance run.",
        "- The research track: overlap estimators, the bootstrap and calibration.",
        "",
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Measure TellGap's cost on synthetic corpora.")
    parser.add_argument("--scales", default="100,1000,5000", help="checkout traces per capture, comma-separated")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--required", type=int, default=9, help="units that must be restored together")
    parser.add_argument("--decoys", type=int, default=7, help="units that do not matter")
    parser.add_argument("--json", type=Path, help="write the raw results here")
    args = parser.parse_args(argv)
    results = {"environment": environment(), "scale": [], "deep_search": None}
    with tempfile.TemporaryDirectory(prefix="tellgap-benchmark-") as scratch:
        for scale in (int(item) for item in args.scales.split(",")):
            row = measure_scale(scale, args.runs, Path(scratch))
            results["scale"].append(row)
            print(
                f"scale {row['traces']} traces: load {row['load_seconds']['median']}s, "
                f"evaluate {row['evaluate_seconds']['median']}s",
                file=sys.stderr,
            )
        results["deep_search"] = measure_deep_search(args.required, args.decoys)
    print(markdown(results))
    if args.json:
        args.json.write_bytes((json.dumps(results, indent=2) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
