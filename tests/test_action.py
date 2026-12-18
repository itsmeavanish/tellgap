"""The action's shell steps, run locally with the GitHub expressions filled in.

The `uses:` steps (checkout, setup-python, upload-artifact) cannot run here;
the first real run taught a lesson they hide, that checkout refuses a path
outside the workspace. Every `run:` step can run here, and does: the base
resolution, the comparison and the enforcement, against the committed example.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from tellgap.documents import dump_json
from tellgap.fixtures.toy_checkout import POLICIES

if not shutil.which("bash"):
    pytest.skip("the action's steps need bash", allow_module_level=True)

#: Named in full: on Windows a bare "bash" can resolve to the WSL launcher, a different shell.
BASH = shutil.which("bash") or "bash"
ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / "action" / "action.yml"
EXPRESSION = re.compile(r"\$\{\{ *([\w.\-]+) *\}\}")


def steps() -> dict[str, dict]:
    return {step["name"]: step for step in yaml.safe_load(ACTION.read_text(encoding="utf-8"))["runs"]["steps"] if "run" in step}


def render(text: str, values: dict[str, str]) -> str:
    """Fill the GitHub expressions in. Expressions a step reads from earlier steps stay empty here."""
    return EXPRESSION.sub(lambda match: values.get(match.group(1), ""), text)


class Machine:
    """Stands in for the runner: a temp directory, an output file and a step summary."""

    def __init__(self, tmp_path: Path, values: dict[str, str]):
        self.root = tmp_path
        self.values = {
            **values,
            "runner.temp": (tmp_path / "runner-temp").as_posix(),
            "github.workspace": (tmp_path / "workspace").as_posix(),
        }
        (tmp_path / "runner-temp").mkdir(exist_ok=True)
        self.output = tmp_path / "github-output.txt"
        self.summary = tmp_path / "step-summary.md"
        self.output.write_text("", encoding="utf-8")
        self.summary.write_text("# Job\n", encoding="utf-8")

    def run(self, name: str, **env: str) -> subprocess.CompletedProcess:
        step = steps()[name]
        environment = dict(os.environ)
        environment.update({key: render(value, self.values) for key, value in step.get("env", {}).items()})
        environment.update(env)
        # Default variables the runner provides to every step. Set, not defaulted:
        # on a real runner they already exist and point at the real machine.
        environment["RUNNER_TEMP"] = self.values["runner.temp"]
        environment["GITHUB_WORKSPACE"] = self.values["github.workspace"]
        environment["GITHUB_OUTPUT"] = self.output.as_posix()
        environment["GITHUB_STEP_SUMMARY"] = self.summary.as_posix()
        environment["PATH"] = str(Path(sys.executable).parent) + os.pathsep + environment["PATH"]
        # The script goes in on stdin as bytes: a multi-line argument would not survive Windows quoting.
        return subprocess.run(
            [BASH, "-e"], input=render(step["run"], self.values).encode("utf-8"), cwd=ROOT, env=environment, capture_output=True
        )

    def outputs(self) -> dict[str, str]:
        return dict(line.split("=", 1) for line in self.output.read_text(encoding="utf-8").splitlines() if "=" in line)


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    # What the base commit would hold: the baseline policy. Written here rather than
    # copied from the working tree, whose collector.json a dogfood pull request changes.
    base = tmp_path / "workspace" / ".tellgap-base" / "examples" / "policies"
    base.mkdir(parents=True)
    (base / "collector.json").write_bytes(dump_json(POLICIES["baseline.json"]).encode("utf-8"))
    return Machine(
        tmp_path,
        {
            "inputs.corpus": "examples/corpus",
            "inputs.baseline-policy": "examples/policies/collector.json",
            "inputs.candidate-policy": "examples/policies/drop-provider-call.json",
            "inputs.analysis": "",
            "inputs.verify-with": "",
            "inputs.cost-mode": "volume",
            "inputs.max-units": "16",
            "inputs.max-evaluations": "20000",
            "inputs.redact": "false",
            "inputs.artifact-retention-days": "14",
            "inputs.on-insufficient": "warn",
            "inputs.base-sha": "",
            "github.event.pull_request.base.sha": "b" * 40,
            "github.event.repository.private": "true",
        },
    )



def test_the_base_commit_comes_from_the_pull_request_or_the_input(machine):
    assert machine.run("Resolve the base commit", BASE_SHA="", PR_BASE_SHA="b" * 40).returncode == 0
    assert machine.outputs()["sha"] == "b" * 40
    machine.output.write_text("", encoding="utf-8")
    assert machine.run("Resolve the base commit", BASE_SHA="c" * 40, PR_BASE_SHA="").returncode == 0
    assert machine.outputs()["sha"] == "c" * 40
    missing = machine.run("Resolve the base commit", BASE_SHA="", PR_BASE_SHA="")
    assert missing.returncode == 2 and "::error::tellgap needs the base commit" in missing.stdout.decode()


def test_a_long_artifact_retention_is_refused(machine):
    refused = machine.run("Resolve the base commit", RETENTION_DAYS="120")
    assert refused.returncode == 2 and "90 or fewer" in refused.stdout.decode()


def test_a_breaking_change_produces_the_witness_the_summary_and_exit_code_1(machine):
    completed = machine.run("Compare the candidate against the baseline")
    assert completed.returncode == 0, completed.stderr.decode()
    outputs = machine.outputs()
    captured = Path(machine.values["runner.temp"], "tellgap-report", "output.txt")
    detail = captured.read_text(encoding="utf-8") if captured.exists() else completed.stderr.decode()
    assert outputs["exit-code"] == "1", detail
    report = json.loads(Path(outputs["report"]).read_text(encoding="utf-8"))
    assert report["exit_code"] == 1 and report["repair"]["restored"][0]["id"] == "drop-provider-call"
    assert report["repair"]["cost_mode"] == "volume"
    summary = machine.summary.read_text(encoding="utf-8")
    assert summary.startswith("# Job\n## TellGap: Regression found")
    assert "**`payment_failure` vs `payment_unreachable`**" in summary
    assert "<details><summary>Full TellGap output</summary>" in summary
    assert Path(outputs["report"]).with_name("summary.md").read_text(encoding="utf-8").startswith("## TellGap")
    assert "regression_found" in Path(outputs["report"]).with_name("output.txt").read_text(encoding="utf-8")


def test_enforcement_maps_the_exit_code(machine):
    for code, mode, expected_code, outcome in [("1", "warn", 1, "fail"), ("3", "warn", 0, "warn"), ("3", "fail", 1, "fail"), ("0", "warn", 0, "pass"), ("2", "warn", 1, "input_error")]:
        machine.output.write_text("", encoding="utf-8")
        completed = machine.run("Apply enforcement", CODE=code, ON_INSUFFICIENT=mode)
        assert completed.returncode == expected_code, completed.stderr.decode()
        assert machine.outputs()["outcome"] == outcome


def test_a_public_repository_redacts_evidence_keys(machine):
    machine.values["github.event.repository.private"] = "false"
    machine.values["inputs.redact"] = "auto"
    assert machine.run("Compare the candidate against the baseline").returncode == 0
    report = json.loads(Path(machine.outputs()["report"]).read_text(encoding="utf-8"))
    assert report["redacted"] is True and "payment/provider-call" not in json.dumps(report)
    assert report["exit_code"] == 1
