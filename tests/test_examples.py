"""The committed examples: reproducible, and each shows one behaviour."""
from __future__ import annotations

from pathlib import Path

import pytest

from tellgap.analysis import load_analysis
from tellgap.cli import evaluate
from tellgap.compare import EXIT_OK, EXIT_REGRESSION
from tellgap.corpus import load_corpus
from tellgap.documents import load_document
from tellgap.fixtures.toy_checkout import POLICIES, write_corpus, write_policies
from tellgap.policy import load_policy

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def files(root: Path) -> dict[str, bytes]:
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file()}


@pytest.mark.parametrize("variant, executions", [("corpus", 1), ("corpus-unstable", 2), ("corpus-incomplete", 1)])
def test_examples_regenerate_byte_for_byte(tmp_path, variant, executions):
    write_corpus(tmp_path, "stable" if variant == "corpus" else variant.removeprefix("corpus-"), executions)
    assert files(tmp_path) == files(EXAMPLES / variant)


def test_policies_regenerate_byte_for_byte(tmp_path):
    write_policies(tmp_path)
    generated = {f"policies/{name}": data for name, data in files(tmp_path).items()}
    assert generated == {name: data for name, data in files(EXAMPLES).items() if name in generated}


def test_collector_policy_is_the_file_this_repository_edits_by_hand():
    # It is deliberately not generator output: a pull request changes it and the
    # repository's own telemetry check judges the change.
    assert "collector.json" not in POLICIES
    assert load_policy(load_document(EXAMPLES / "policies" / "collector.json")).rules


def test_examples_use_lf_line_endings():
    for path in EXAMPLES.rglob("*"):
        if path.is_file():
            assert b"\r\n" not in path.read_bytes(), path


@pytest.mark.parametrize(
    "candidate, expected_exit, regressed",
    [
        ("baseline.json", EXIT_OK, set()),
        ("drop-email.json", EXIT_OK, set()),
        ("mask-provider-status.json", EXIT_OK, set()),
        ("drop-provider-call.json", EXIT_REGRESSION, {("payment_failure", "payment_unreachable")}),
        (
            "overlapping-drops.json",
            EXIT_REGRESSION,
            {("payment_failure", "payment_unreachable")},
        ),
        (
            "drop-provider-and-retries.json",
            EXIT_REGRESSION,
            {("payment_failure", "payment_unreachable"), ("payment_failure", "provider_busy"), ("payment_unreachable", "provider_busy")},
        ),
    ],
)
def test_each_example_policy_has_the_behaviour_the_docs_describe(candidate, expected_exit, regressed):
    root = EXAMPLES / "corpus"
    corpus = load_corpus(root)
    result = evaluate(
        "check",
        corpus,
        load_analysis(load_document(root / "analysis.json")),
        load_policy(POLICIES["baseline.json"]),
        load_policy(POLICIES[candidate]),
        cost_mode="volume",
    )
    assert result["exit_code"] == expected_exit
    assert {(c["left"], c["right"]) for c in result["comparisons"] if c["verdict"] == "regression"} == regressed
    if regressed:
        assert [rule["id"] for rule in result["repair"]["restored"]]
    else:
        assert "repair" not in result


def test_every_toy_scenario_is_apart_from_every_other_at_baseline():
    root = EXAMPLES / "corpus"
    result = evaluate(
        "check",
        load_corpus(root),
        load_analysis(load_document(root / "analysis.json")),
        load_policy(POLICIES["baseline.json"]),
        load_policy(POLICIES["baseline.json"]),
        repair=False,
    )
    assert all(c["verdict"] == "unaffected" for c in result["comparisons"])
    assert result["coverage"]["blocking_comparisons"] == 10
    assert all(state["status"] == "ok" for state in result["screen"]["baseline"].values())
