"""Run TellGap on the OpenTelemetry Demo capture set ("demo-slice") and record what it says.

    python experiments/real-data-slice/run.py --slice <demo-slice directory> --out <output directory>

``demo-slice`` is the capture run's directory: ``captures/``, ``oracle/`` and
``manifests/`` as the capture run left them. The script builds TellGap corpora
from it (``build_corpus.py``), runs the acceptance cases through the real
``tellgap`` code, and writes each case's Markdown report plus one compact
``results.json``. The captures themselves stay where they are; nothing here
changes them.

This is experiment code. It is not part of the package.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from tellgap.cli import evaluate  # noqa: E402
from tellgap.compare import EXIT_INSUFFICIENT, EXIT_OK, EXIT_REGRESSION  # noqa: E402
from tellgap.documents import dump_json, load_document  # noqa: E402
from tellgap.report import to_markdown  # noqa: E402

from build_corpus import SCENARIOS, build  # noqa: E402

BASELINE = {"schema_version": "1.0", "rules": []}
DROP_PAYMENT = {
    "schema_version": "1.0",
    "rules": [{"id": "drop-payment", "kind": "drop_spans", "when": {"service": ["payment"]}}],
}
DROP_PAYMENT_AND_EDGE = {
    "schema_version": "1.0",
    "rules": [
        DROP_PAYMENT["rules"][0],
        {"id": "drop-frontend", "kind": "drop_spans", "when": {"service": ["frontend"]}},
        {"id": "drop-frontend-proxy", "kind": "drop_spans", "when": {"service": ["frontend-proxy"]}},
    ],
}


def compact(result: dict) -> dict:
    """The result without the bulky witness bodies: enough to check every claim in the note."""
    comparisons = []
    for entry in result["comparisons"]:
        row = {
            "left": entry["left"],
            "right": entry["right"],
            "type": entry["type"],
            "verdict": entry["verdict"],
            "baseline_distinct": entry["baseline_distinct"],
            "candidate_distinct": entry["candidate_distinct"],
        }
        if entry.get("witnesses"):
            row["shared_evidence_vectors"] = entry["witnesses"]["count"]
            row["shared_vector_entries"] = len(entry["witnesses"]["shown"][0]["shared_vector"])
            row["baseline_difference"] = entry["witnesses"]["shown"][0]["baseline_difference"]
        if entry.get("collision_fraction"):
            row["collision_fraction"] = entry["collision_fraction"]
        if "separating_vectors" in entry:
            separating = entry["separating_vectors"]
            row["separating_vectors"] = {
                "baseline": separating["baseline"],
                "candidate": separating["candidate"],
                "lost": separating["lost_count"],
                "kept_entries": [len(vector) for vector in separating["kept"]],
            }
        comparisons.append(row)
    repair = result.get("repair")
    return {
        "mode": result["mode"],
        "exit_code": result["exit_code"],
        "exit_name": result["exit_name"],
        "corpus": {
            key: result["corpus"][key] for key in ("id", "sensitivity", "captures", "scenarios", "failure_classes")
        },
        "capture_digests": result["corpus"]["digests"],
        "analysis": result["analysis"],
        "policies": result["policies"],
        "coverage": result["coverage"],
        "screen": {
            view: {name: (state["status"], state["reasons"], state["observations_per_capture"]) for name, state in views.items()}
            for view, views in result["screen"].items()
        },
        "comparisons": comparisons,
        "repair": None
        if repair is None
        else {
            "label": repair["label"],
            "cost": repair["cost"],
            "cost_mode": repair["cost_mode"],
            "restored": [rule["id"] for rule in repair["restored"]],
            "units": [(unit["id"], unit["single_cost"]) for unit in repair["units"]],
            "evaluations": repair["search"]["evaluations"],
            "alternatives": repair["alternatives"],
        },
    }


def case(out: Path, name: str, mode: str, corpus, analysis, baseline, candidate, *, cost_mode="volume") -> dict:
    result = evaluate(
        mode,
        corpus,
        analysis,
        baseline,
        candidate,
        label="policy" if mode == "audit" else "candidate",
        cost_mode=cost_mode,
    )
    (out / f"{name}.md").write_bytes(to_markdown(result).encode("utf-8"))
    return compact(result)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run TellGap on the demo-slice capture set.")
    parser.add_argument("--slice", type=Path, required=True, help="the capture run's directory")
    parser.add_argument("--out", type=Path, required=True, help="where to write reports and results.json")
    parser.add_argument("--work", type=Path, help="where to build the corpora (default: a directory beside --out)")
    args = parser.parse_args(argv)
    from tellgap.analysis import load_analysis
    from tellgap.corpus import load_corpus
    from tellgap.policy import load_policy

    args.out.mkdir(parents=True, exist_ok=True)
    work = args.work or args.out.parent / "demo-slice-corpora"
    steady = build(args.slice, work / "steady", with_warmup=False)
    warmed = build(args.slice, work / "with-warmup", with_warmup=True)

    def ready(root: Path):
        return load_corpus(root), load_analysis(load_document(root / "analysis.json"))

    steady_corpus, steady_analysis = ready(steady)
    warmed_corpus, warmed_analysis = ready(warmed)
    baseline, drop_payment, drop_edge = (load_policy(policy) for policy in (BASELINE, DROP_PAYMENT, DROP_PAYMENT_AND_EDGE))

    results = {"demo_commit": "64e6e8d48ea10d91f2e221d62b727f0c74440ef8", "cases": {}}
    results["cases"]["harmless_change"] = case(args.out, "harmless_change", "check", steady_corpus, steady_analysis, baseline, drop_payment)
    results["cases"]["failing_change"] = case(args.out, "failing_change", "check", steady_corpus, steady_analysis, baseline, drop_edge)
    results["cases"]["existing_ambiguity_audit"] = case(args.out, "existing_ambiguity_audit", "audit", steady_corpus, steady_analysis, baseline, baseline)
    results["cases"]["harmless_change_on_corpus_with_warmup"] = case(
        args.out, "harmless_change_on_corpus_with_warmup", "check", warmed_corpus, warmed_analysis, baseline, drop_payment
    )

    expected = {
        "harmless_change": EXIT_OK,
        "failing_change": EXIT_REGRESSION,
        "existing_ambiguity_audit": EXIT_OK,
        "harmless_change_on_corpus_with_warmup": EXIT_INSUFFICIENT,
    }
    for name, code in expected.items():
        actual = results["cases"][name]["exit_code"]
        print(f"{name}: exit {actual} ({results['cases'][name]['exit_name']}){'' if actual == code else '  UNEXPECTED, expected ' + str(code)}")
    results["all_as_expected"] = all(results["cases"][name]["exit_code"] == code for name, code in expected.items())
    (args.out / "results.json").write_bytes(dump_json(results).encode("utf-8"))
    print(f"written to {args.out}")
    return 0 if results["all_as_expected"] else 1


if __name__ == "__main__":
    sys.exit(main())
