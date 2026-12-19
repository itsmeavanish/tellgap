"""The command line end to end: exit codes, outputs, determinism."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tellgap import __version__, cli

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
POLICIES = EXAMPLES / "policies"


def policy(name: str) -> str:
    return str(POLICIES / name)


def corpus(name: str = "corpus") -> str:
    return str(EXAMPLES / name)


@pytest.mark.parametrize(
    "directory, candidate, expected",
    [
        ("corpus", "drop-email.json", 0),
        ("corpus", "mask-provider-status.json", 0),
        ("corpus", "baseline.json", 0),
        ("corpus", "drop-provider-call.json", 1),
        ("corpus", "drop-provider-and-retries.json", 1),
        ("corpus", "overlapping-drops.json", 1),
        ("corpus-unstable", "drop-email.json", 3),
        ("corpus-incomplete", "drop-email.json", 3),
    ],
)
def test_check_exit_codes(capsys, directory, candidate, expected):
    assert cli.main(["check", corpus(directory), "--base", policy("baseline.json"), "--candidate", policy(candidate)]) == expected
    out = capsys.readouterr().out
    assert f"exit {expected}" in out


def test_input_errors_are_reported_without_a_traceback(capsys, tmp_path):
    for arguments in [
        ["check", str(tmp_path / "missing"), "--base", policy("baseline.json"), "--candidate", policy("drop-email.json")],
        ["check", corpus(), "--base", policy("baseline.json"), "--candidate", str(tmp_path / "nope.json")],
        ["check", corpus(), "--base", policy("baseline.json"), "--candidate", str(tmp_path)],
        ["validate", str(tmp_path)],
    ]:
        assert cli.main(arguments) == 2
        assert "input error" in capsys.readouterr().err
    broken = tmp_path / "broken.json"
    broken.write_text('{"rules": [{"id": "x", "kind": "sample"}]}', encoding="utf-8")
    assert cli.main(["check", corpus(), "--base", policy("baseline.json"), "--candidate", str(broken)]) == 2
    assert "kind must be one of" in capsys.readouterr().err
    bad_analysis = tmp_path / "analysis.json"
    bad_analysis.write_text('{"representation": "K9"}', encoding="utf-8")
    assert cli.main(["check", corpus(), "--base", policy("baseline.json"), "--candidate", policy("drop-email.json"), "--analysis", str(bad_analysis)]) == 2
    assert "representation" in capsys.readouterr().err


def run_json(capsys, *extra: str) -> dict:
    assert cli.main(["check", corpus(), "--base", policy("baseline.json"), "--candidate", policy("drop-provider-call.json"), "--json", "-", *extra]) == 1
    return json.loads(capsys.readouterr().out)


def regressed(result: dict) -> dict:
    """The one comparison the drop-provider-call example breaks."""
    (entry,) = [c for c in result["comparisons"] if c["verdict"] == "regression"]
    return entry


def test_json_output_is_the_only_stdout_and_is_byte_identical_across_runs(capsys):
    first = run_json(capsys)
    assert cli.main(["check", corpus(), "--base", policy("baseline.json"), "--candidate", policy("drop-provider-call.json"), "--json", "-"]) == 1
    second = capsys.readouterr().out
    assert json.loads(second) == first
    assert cli.main(["check", corpus(), "--base", policy("baseline.json"), "--candidate", policy("drop-provider-call.json"), "--json", "-"]) == 1
    assert capsys.readouterr().out == second
    assert second.startswith("{\n") and second.endswith("}\n")


def test_the_result_carries_what_a_pull_request_needs_to_reproduce_it(capsys):
    result = run_json(capsys)
    assert result["tellgap_version"] == __version__
    assert (result["mode"], result["exit_code"], result["exit_name"]) == ("check", 1, "regression_found")
    assert result["corpus"]["id"] == "toy-checkout" and result["corpus"]["sensitivity"] == "synthetic"
    assert len(result["corpus"]["digests"]) == 5
    assert result["analysis"]["representation"] == "K1"
    assert [rule["id"] for rule in result["policies"]["change"]["added"]] == ["drop-provider-call"]
    assert result["policies"]["baseline"]["sha256"] != result["policies"]["candidate"]["sha256"]
    assert [(c["left"], c["right"]) for c in result["comparisons"] if c["verdict"] == "regression"] == [
        ("payment_failure", "payment_unreachable")
    ]
    assert result["repair"]["label"] == "optimal"
    assert result["coverage"]["blocking_comparisons"] == 10


def test_markdown_and_summary_outputs(capsys, tmp_path):
    summary = tmp_path / "summary.md"
    summary.write_text("# Pull request\n", encoding="utf-8")
    arguments = ["check", corpus(), "--base", policy("baseline.json"), "--candidate", policy("drop-provider-call.json"), "--summary", str(summary)]
    assert cli.main([*arguments, "--markdown", "-"]) == 1
    out = capsys.readouterr().out
    assert out.startswith("## TellGap: Regression found") and "exit code" not in out
    assert "| Candidate |" in out and "**regression**" in out
    assert summary.read_text(encoding="utf-8").startswith("# Pull request\n## TellGap: Regression found")
    markdown_file = tmp_path / "report.md"
    assert cli.main([*arguments, "--markdown", str(markdown_file)]) == 1
    assert markdown_file.read_text(encoding="utf-8") == out
    json_file = tmp_path / "report.json"
    assert cli.main([*arguments, "--json", str(json_file), "--markdown", str(markdown_file)]) == 1
    stdout = capsys.readouterr().out
    assert stdout.startswith("tellgap ") and stdout.rstrip().endswith("exit 1 · regression_found")
    assert json.loads(json_file.read_text(encoding="utf-8"))["exit_code"] == 1


def test_redaction_hides_evidence_keys_and_leaves_the_verdict_alone(capsys):
    plain = run_json(capsys)
    redacted = run_json(capsys, "--redact")
    text = json.dumps(redacted)
    assert redacted["redacted"] is True and "payment/provider-call" not in text
    assert redacted["exit_code"] == plain["exit_code"]
    witness = regressed(redacted)["witnesses"]["shown"][0]
    assert witness["shared_vector"][0][0].startswith("key-")
    plain_witness = regressed(plain)["witnesses"]["shown"][0]
    assert len(witness["shared_vector"]) == len(plain_witness["shared_vector"])
    assert witness["shared_vector"][-1][0].startswith("key-")
    assert plain_witness["shared_vector"][-1][0] == "payment/charge[ERROR]"


def test_identity_is_revealed_only_on_request(capsys):
    hidden = regressed(run_json(capsys))["witnesses"]["shown"][0]["left"]
    shown = regressed(run_json(capsys, "--reveal-identity"))["witnesses"]["shown"][0]["left"]
    assert "trace_id" not in hidden and "slot" not in hidden
    assert len(shown["trace_id"]) == 32 and shown["slot"].startswith("checkout-")


def test_repair_options(capsys):
    assert run_json(capsys, "--no-repair").get("repair") is None
    volume = run_json(capsys, "--cost-mode", "volume")["repair"]
    assert (volume["label"], volume["cost"], volume["cost_mode"]) == ("optimal", 15.0, "volume")
    unproven = run_json(capsys, "--max-evaluations", "0")["repair"]
    assert (unproven["label"], unproven["search"]["complete"]) == ("feasible", False)
    verified = run_json(capsys, "--verify-with", corpus())["verification"]
    assert verified["summary"] == "the restored policy separates every blocking pair the candidate broke"
    assert verified["restored_exit_code"] == 0
    unevaluable = run_json(capsys, "--verify-with", corpus("corpus-unstable"))["verification"]
    assert unevaluable["summary"] == "the restored policy could not be evaluated on this capture set"


def test_analysis_override(capsys, tmp_path):
    analysis = tmp_path / "k0.json"
    analysis.write_text('{"representation": "K0"}', encoding="utf-8")
    arguments = ["check", corpus(), "--base", policy("baseline.json"), "--candidate", policy("drop-provider-call.json"), "--json", "-", "--analysis", str(analysis)]
    assert cli.main(arguments) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["analysis"]["representation"] == "K0"
    # Counts without status cannot tell a declined card from an outage even at baseline,
    # so taking the provider call away is not a regression under K0. The representation decides.
    verdicts = {(c["left"], c["right"]): c["verdict"] for c in result["comparisons"]}
    assert verdicts["payment_failure", "payment_unreachable"] == "persistent"
    assert verdicts["payment_unreachable", "provider_busy"] == "unaffected"


def test_without_an_analysis_file_the_defaults_apply(capsys, tmp_path):
    from tellgap.fixtures.toy_checkout import write_corpus

    write_corpus(tmp_path)
    (tmp_path / "analysis.json").unlink()
    assert cli.main(["check", str(tmp_path), "--base", policy("baseline.json"), "--candidate", policy("drop-provider-call.json"), "--json", "-"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["analysis"] == {
        "scope": "trace",
        "selection": {"type": "workflow", "workflow": [], "symptom": [], "slot_attribute": None},
        "representation": "K1",
        "required_repeats": 1,
    }


def test_validate_and_audit(capsys, tmp_path):
    assert cli.main(["validate", corpus()]) == 0
    assert 'ok: corpus "toy-checkout" (synthetic) · 5 captures · 5 scenarios' in capsys.readouterr().out
    assert cli.main(["validate", str(tmp_path)]) == 2
    assert cli.main(["audit", corpus(), "--policy", policy("baseline.json")]) == 0
    assert "exit 0 · no_collision_on_corpus" in capsys.readouterr().out
    assert cli.main(["audit", corpus(), "--policy", policy("drop-provider-call.json")]) == 1
    out = capsys.readouterr().out
    assert "exit 1 · collision_found" in out and "candidate: +0 rules" in out


def test_demo_writes_a_reproducible_example(capsys, tmp_path):
    first, second = tmp_path / "one", tmp_path / "two"
    assert cli.main(["demo", str(first)]) == 1
    out = capsys.readouterr().out
    assert "repair: optimal" in out and "restore drop-provider-call" in out
    assert cli.main(["demo", str(second)]) == 1
    assert capsys.readouterr().out.replace(str(second), "") == out.replace(str(first), "")
    for path in sorted(first.rglob("*")):
        if path.is_file():
            assert path.read_bytes() == (second / path.relative_to(first)).read_bytes()
    for name in ("corpus/analysis.json", "corpus/corpus.json", "policies/baseline.json", "policies/drop-email.json"):
        assert (first / name).exists()
    assert cli.main(["demo", str(tmp_path / "three"), "--candidate", "drop-email.json"]) == 0
    assert "exit 0 · no_regression_on_corpus" in capsys.readouterr().out


def test_version_and_help(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--version"])
    assert exit_info.value.code == 0 and f"tellgap {__version__}" in capsys.readouterr().out
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--help"])
    assert exit_info.value.code == 0
    with pytest.raises(SystemExit):
        cli.main(["check"])


def test_the_installed_entry_point_returns_the_exit_code(tmp_path):
    script = tmp_path / "run.py"
    script.write_text("import sys\nfrom tellgap.cli import main\nsys.exit(main())\n", encoding="utf-8")
    completed = subprocess.run(
        [sys.executable, "-I", str(script), "check", corpus(), "--base", policy("baseline.json"), "--candidate", policy("drop-provider-call.json")],
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 1, completed.stderr
    assert completed.stderr == "" and "regression_found" in completed.stdout


def test_a_rule_matching_a_non_string_attribute_is_flagged(capsys, tmp_path):
    from tellgap.fixtures.toy_checkout import manifest

    def write(scenario, status):
        """One capture of two traces whose only attribute is an integer."""
        directory = tmp_path / "typed" / scenario / "run-1"
        directory.mkdir(parents=True)
        spans = [
            {
                "traceId": f"{index + 1:032x}",
                "spanId": f"{index + 1:016x}",
                "parentSpanId": "",
                "name": "checkout",
                "kind": 1,
                "status": {"code": status},
                "attributes": [{"key": "attempt", "value": {"intValue": 1}}],
            }
            for index in range(2)
        ]
        resource = {"attributes": [{"key": "service.name", "value": {"stringValue": "payment"}}]}
        document = {"resourceSpans": [{"resource": resource, "scopeSpans": [{"spans": spans}]}]}
        (directory / "spans.json").write_text(json.dumps(document), encoding="utf-8")
        entry = manifest("payment_failure", "run-1", None, 2)
        entry["identity"].update(corpus_id="typed", capture_id=scenario, scenario_id=scenario, failure_class=scenario)
        (directory / "manifest.json").write_text(json.dumps(entry), encoding="utf-8")

    write("card", 2)
    write("down", 1)
    (tmp_path / "typed" / "corpus.json").write_text(
        json.dumps({"captures": ["card/run-1", "down/run-1"]}), encoding="utf-8"
    )
    candidate = tmp_path / "candidate.json"
    candidate.write_text(
        json.dumps({"rules": [{"id": "d", "kind": "drop_spans", "when": {"attributes": {"attempt": "1"}}}]}),
        encoding="utf-8",
    )
    arguments = ["check", str(tmp_path / "typed"), "--base", policy("baseline.json"), "--candidate", str(candidate)]
    assert cli.main([*arguments, "--json", "-"]) == 1
    result = json.loads(capsys.readouterr().out)
    notes = result["conformance"]["notes"]
    assert [(n["policy"], n["rule"], n["attribute"], n["spans_with_non_string_value"]) for n in notes] == [
        ("candidate", "d", "attempt", 4)
    ]
    assert "cannot hide one" in result["conformance"]["statement"]
    assert cli.main([*arguments, "--markdown", "-"]) == 1
    assert "**Conformance note.**" in capsys.readouterr().out
    # The committed examples hold only string attributes, so they carry no note.
    assert "conformance" not in run_json(capsys)
