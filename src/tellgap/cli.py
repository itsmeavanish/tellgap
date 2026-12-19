"""The command line: ``tellgap check``, ``tellgap audit``, ``tellgap validate``, ``tellgap demo``."""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path
from typing import Any, Sequence

from . import __version__
from .analysis import Analysis, load_analysis
from .compare import (
    EXIT_INPUT_ERROR,
    EXIT_INSUFFICIENT,
    EXIT_OK,
    EXIT_NAMES,
    EXIT_REGRESSION,
    Engine,
    audit_exit_code,
    check_exit_code,
)
from .corpus import Corpus, load_corpus
from .documents import load_document
from .enforce import ON_INSUFFICIENT, enforce
from .policy import Policy, load_policy
from .repair import COST_MODES, MAX_EVALUATIONS, MAX_UNITS, Repairer
from .report import policy_change, policy_digest, redact, to_json, to_markdown, to_text

DESCRIPTION = "A test for your telemetry: fails when a change would make two recorded failures impossible to tell apart."

AUDIT_EXIT_NAMES = {
    EXIT_OK: "no_collision_on_corpus",
    EXIT_REGRESSION: "collision_found",
    EXIT_INSUFFICIENT: "insufficient_evidence",
}


def _load_policy(path: Path) -> Policy:
    return load_policy(load_document(path))


def _load_analysis(corpus_root: Path, path: Path | None) -> Analysis:
    if path is None:
        default = corpus_root / "analysis.json"
        path = default if default.exists() else None
    return load_analysis(load_document(path) if path else None)


def _corpus_summary(corpus: Corpus) -> dict[str, Any]:
    return {
        "id": corpus.id,
        "sensitivity": corpus.sensitivity,
        "captures": len(corpus.captures),
        "capture_ids": sorted(capture.capture_id for capture in corpus.captures),
        "digests": corpus.digest_map(),
        "scenarios": len(corpus.scenarios),
        "failure_classes": len(corpus.classes),
    }


def _policy_summary(policy: Policy) -> dict[str, Any]:
    return {"rules": len(policy.rules), "sha256": policy_digest(policy)}


def verify(built: Corpus, analysis: Analysis, baseline: Policy, candidate: Policy, restored: Policy) -> dict[str, Any]:
    """Run the same comparison on captures that played no part in choosing the restoration."""
    engine = Engine(built, analysis)
    candidate_exit = check_exit_code(engine.evaluate(baseline, candidate, "candidate"))
    restored_exit = check_exit_code(engine.evaluate(baseline, restored, "restored"))
    if candidate_exit != EXIT_REGRESSION:
        summary = "the candidate does not regress on this capture set, so it can neither confirm nor refute the restoration"
    elif restored_exit == EXIT_OK:
        summary = "the restored policy separates every blocking pair the candidate broke"
    elif restored_exit == EXIT_REGRESSION:
        summary = "a regression remains under the restored policy"
    else:
        summary = "the restored policy could not be evaluated on this capture set"
    return {
        "corpus": built.id,
        "captures": len(built.captures),
        "digests": built.digest_map(),
        "candidate_exit_code": candidate_exit,
        "restored_exit_code": restored_exit,
        "summary": summary,
    }


def conformance_notes(engine: Engine, label: str, policy: Policy) -> list[dict[str, Any]]:
    """Attribute conditions that touch a value which was not a string in the record.

    TellGap matches attribute values by their rendered text. The Collector
    compares typed values, so a condition written with a string literal does not
    match there. TellGap can then report a drop the Collector does not make:
    an extra collision, never a hidden one.
    """
    notes = []
    for rule in policy.rules:
        for key in rule.when.get("attributes", {}):
            count = sum(
                1
                for observations in engine.observations.values()
                for obs in observations
                for span in obs.spans
                if key in span.typed
            )
            if count:
                notes.append(
                    {"policy": label, "rule": rule.id, "attribute": key, "spans_with_non_string_value": count}
                )
    return notes


def evaluate(
    mode: str,
    corpus: Corpus,
    analysis: Analysis,
    baseline: Policy,
    candidate: Policy,
    label: str = "candidate",
    *,
    reveal_identity: bool = False,
    redact_keys: bool = False,
    repair: bool = True,
    cost_mode: str = "uniform",
    max_units: int = MAX_UNITS,
    max_evaluations: int = MAX_EVALUATIONS,
    verify_with: Path | None = None,
) -> dict[str, Any]:
    """Everything a run produces, in one dictionary that the renderers take unchanged."""
    engine = Engine(corpus, analysis)
    evaluation = engine.evaluate(baseline, candidate, label, reveal_identity=reveal_identity)
    if mode == "audit":
        # Audit compares the policy with itself: what it cannot tell apart, it already could not.
        exit_code = audit_exit_code(evaluation)
        names = AUDIT_EXIT_NAMES
    else:
        exit_code = check_exit_code(evaluation)
        names = EXIT_NAMES
    result: dict[str, Any] = {
        "tellgap_version": __version__,
        "mode": mode,
        "exit_code": exit_code,
        "exit_name": names[exit_code],
        "corpus": _corpus_summary(corpus),
        "analysis": analysis.to_json(),
        "policies": {
            "baseline": _policy_summary(baseline),
            label: _policy_summary(candidate),
            "change": policy_change(baseline, candidate),
        },
        **evaluation,
    }
    notes = conformance_notes(engine, "baseline", baseline) + conformance_notes(engine, label, candidate)
    if notes:
        result["conformance"] = {
            "notes": notes,
            "statement": (
                "Attribute conditions compare rendered text. A Collector condition written with a string "
                "literal does not match a value that was not a string. TellGap does, which can add a "
                "collision; it cannot hide one."
            ),
        }
    if mode == "check" and exit_code == EXIT_REGRESSION and repair:
        search = Repairer(engine, baseline, candidate, cost_mode, max_units, max_evaluations)
        result["repair"] = search.run()
        if verify_with is not None and search.best is not None:
            result["verification"] = verify(
                load_corpus(verify_with), analysis, baseline, candidate, search.policy(search.best)
            )
    return redact(result) if redact_keys else result


def _emit(args: argparse.Namespace, result: dict[str, Any]) -> None:
    json_text, markdown, text = to_json(result), to_markdown(result), to_text(result)
    if args.summary:
        summary_path = Path(args.summary)
        existing = summary_path.read_text(encoding="utf-8") if summary_path.exists() else ""
        separator = "\n" if existing and not existing.endswith("\n") else ""
        summary_path.write_bytes((existing + separator + markdown).encode("utf-8"))
    stdout: list[str] = []
    for destination, content in ((args.json, json_text), (args.markdown, markdown)):
        if destination == "-":
            stdout.append(content)
        elif destination:
            Path(destination).write_bytes(content.encode("utf-8"))
    if not stdout:
        stdout.append(text)
    sys.stdout.write("".join(stdout))


def _add_output_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", metavar="PATH", help="write the full result as JSON ('-' for stdout)")
    parser.add_argument("--markdown", metavar="PATH", help="write a pull-request summary as Markdown ('-' for stdout)")
    parser.add_argument(
        "--summary", metavar="PATH", help="append the Markdown summary to this file ($GITHUB_STEP_SUMMARY)"
    )
    parser.add_argument("--redact", action="store_true", help="replace evidence keys with key-N names")
    parser.add_argument("--reveal-identity", action="store_true", help="include trace ids and slots in witnesses")


def _add_repair_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--cost-mode",
        choices=COST_MODES,
        default="uniform",
        help="uniform: rules given back (default); volume: telemetry values returned",
    )
    parser.add_argument(
        "--max-units", type=int, default=MAX_UNITS, help="enumerate subsets up to this many units (default 16)"
    )
    parser.add_argument(
        "--max-evaluations", type=int, default=MAX_EVALUATIONS, help="stop the search after this many subsets"
    )
    parser.add_argument("--no-repair", action="store_true", help="do not look for a restoration")
    parser.add_argument(
        "--verify-with", metavar="CORPUS", type=Path, help="check the restoration on a separate capture set"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tellgap", description=DESCRIPTION)
    parser.add_argument("--version", action="version", version=f"tellgap {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    check = commands.add_parser("check", help="compare a candidate telemetry policy against the baseline")
    check.add_argument("corpus", type=Path, help="corpus directory")
    check.add_argument("--base", dest="baseline", required=True, type=Path, help="baseline policy (base commit)")
    check.add_argument("--candidate", required=True, type=Path, help="candidate policy (pull request)")
    check.add_argument(
        "--analysis", type=Path, help="analysis configuration (default: CORPUS/analysis.json, else built-in defaults)"
    )
    _add_repair_arguments(check)
    _add_output_arguments(check)

    audit = commands.add_parser("audit", help="list every pair of failure classes one policy cannot tell apart")
    audit.add_argument("corpus", type=Path)
    audit.add_argument("--policy", required=True, type=Path)
    audit.add_argument("--analysis", type=Path)
    _add_output_arguments(audit)

    validate = commands.add_parser("validate", help="load a corpus and report what it contains")
    validate.add_argument("corpus", type=Path)

    enforce_command = commands.add_parser(
        "enforce", help="map a tellgap exit code to a job result (used by CI wrappers)"
    )
    enforce_command.add_argument("--exit-code", dest="exit_code", type=int, required=True)
    enforce_command.add_argument("--on-insufficient", choices=ON_INSUFFICIENT, default="warn")
    enforce_command.add_argument("--message", default="", help="text to print with the outcome")

    demo = commands.add_parser("demo", help="write the toy corpus and policies, then run the example check")
    demo.add_argument("directory", nargs="?", type=Path, help="where to write (default: a new temporary directory)")
    demo.add_argument("--candidate", default="drop-provider-call.json", help="which example policy to test")
    _add_output_arguments(demo)
    return parser


def _run_check(args: argparse.Namespace) -> int:
    corpus = load_corpus(args.corpus)
    result = evaluate(
        "check",
        corpus,
        _load_analysis(args.corpus, args.analysis),
        _load_policy(args.baseline),
        _load_policy(args.candidate),
        reveal_identity=args.reveal_identity,
        redact_keys=args.redact,
        repair=not args.no_repair,
        cost_mode=args.cost_mode,
        max_units=args.max_units,
        max_evaluations=args.max_evaluations,
        verify_with=args.verify_with,
    )
    _emit(args, result)
    return result["exit_code"]


def _run_audit(args: argparse.Namespace) -> int:
    corpus = load_corpus(args.corpus)
    policy = _load_policy(args.policy)
    result = evaluate(
        "audit",
        corpus,
        _load_analysis(args.corpus, args.analysis),
        policy,
        policy,
        label="policy",
        reveal_identity=args.reveal_identity,
        redact_keys=args.redact,
        repair=False,
    )
    _emit(args, result)
    return result["exit_code"]


def _run_validate(args: argparse.Namespace) -> int:
    corpus = load_corpus(args.corpus)
    classes = ", ".join(f"{name} ({role})" for name, role in sorted(corpus.roles.items()))
    sys.stdout.write(
        f"ok: corpus \"{corpus.id}\" ({corpus.sensitivity}) · {len(corpus.captures)} captures · "
        f"{len(corpus.scenarios)} scenarios · classes: {classes}\n"
    )
    return EXIT_OK


def _run_demo(args: argparse.Namespace) -> int:
    from .fixtures.toy_checkout import write_corpus, write_policies

    directory = args.directory or Path(tempfile.mkdtemp(prefix="tellgap-demo-"))
    write_corpus(directory / "corpus")
    write_policies(directory / "policies")
    corpus = load_corpus(directory / "corpus")
    result = evaluate(
        "check",
        corpus,
        _load_analysis(directory / "corpus", None),
        _load_policy(directory / "policies" / "baseline.json"),
        _load_policy(directory / "policies" / args.candidate),
        reveal_identity=args.reveal_identity,
        redact_keys=args.redact,
        cost_mode="volume",
    )
    _emit(args, result)
    sys.stdout.write(f"\nwritten to {directory}\n")
    return result["exit_code"]


def _run_enforce(args: argparse.Namespace) -> int:
    outcome, code = enforce(args.exit_code, args.on_insufficient)
    text = f"tellgap: {outcome} (exit code {args.exit_code}). {args.message}".strip()
    if outcome in ("fail", "input_error"):
        sys.stderr.write(f"::error::{text}\n")
    elif outcome == "warn":
        sys.stdout.write(f"::warning::{text}\n")
    else:
        sys.stdout.write(f"{text}\n")
    sys.stdout.write(f"outcome={outcome}\n")
    return code


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    handlers = {
        "check": _run_check,
        "audit": _run_audit,
        "validate": _run_validate,
        "demo": _run_demo,
        "enforce": _run_enforce,
    }
    try:
        return handlers[args.command](args)
    except (ValueError, OSError) as exc:
        sys.stderr.write(f"tellgap: input error: {exc}\n")
        return EXIT_INPUT_ERROR


if __name__ == "__main__":
    sys.exit(main())
