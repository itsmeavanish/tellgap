"""The workflows and the action: valid YAML, read-only permissions, well-formed shell.

What GitHub does with the expressions cannot be checked here; see test_action.py
for the shell steps themselves, run locally.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_every_shell_block_parses_and_permissions_are_read_only():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_workflows.py")], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert "problem(s)" in result.stdout and "0 problem(s)" in result.stdout


def test_actions_are_pinned_to_commit_shas():
    yaml = pytest.importorskip("yaml")
    for path in list((ROOT / ".github" / "workflows").glob("*.yml")) + [ROOT / "action" / "action.yml"]:
        text = path.read_text(encoding="utf-8")
        for line in text.splitlines():
            if "uses:" in line and "./" not in line:
                ref = line.split("uses:", 1)[1].split("#", 1)[0].strip()
                assert "@" in ref, f"{path.name}: {ref} is not pinned"
                assert len(ref.split("@", 1)[1]) == 40 and all(c in "0123456789abcdef" for c in ref.split("@", 1)[1]), (
                    f"{path.name}: {ref} must point at a full commit SHA"
                )
        if "runs" in text and "using: composite" in text:
            document = yaml.safe_load(text)
            assert set(document["inputs"]) >= {"corpus", "baseline-policy", "candidate-policy"}
