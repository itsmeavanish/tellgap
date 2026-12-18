"""Parse the workflow and action files and syntax-check every shell block.

    python scripts/check_workflows.py

GitHub expressions are replaced by placeholder values first, so this checks
structure and shell syntax, not what GitHub will make of the expressions.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
EXPRESSION = re.compile(r"\$\{\{[^}]*\}\}")
PLACEHOLDER = "placeholder"
#: Named in full because on Windows a bare "bash" can resolve to the WSL launcher,
#: which runs a different shell and drops the environment it was given.
BASH = shutil.which("bash") or "bash"


def run_blocks(document, path: Path):
    if "runs" in document:
        for index, step in enumerate(document["runs"].get("steps", [])):
            if "run" in step:
                yield f"{path.name} step {index} ({step.get('name', 'unnamed')})", step["run"]
        return
    for job, body in document.get("jobs", {}).items():
        for index, step in enumerate(body.get("steps", [])):
            if "run" in step:
                yield f"{path.name} {job} step {index} ({step.get('name', 'unnamed')})", step["run"]


def main() -> int:
    failures = 0
    checked = 0
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")) + [ROOT / "action" / "action.yml"]:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        if "jobs" in document:
            permissions = document.get("permissions")
            if permissions != {"contents": "read"}:
                print(f"{path.name}: permissions must be 'contents: read', found {permissions!r}", file=sys.stderr)
                failures += 1
        for name, script in run_blocks(document, path):
            checked += 1
            # Bytes, not text: on Windows, text mode would turn the newlines into CRLF.
            result = subprocess.run(
                [BASH, "-n"], input=EXPRESSION.sub(PLACEHOLDER, script).encode("utf-8"), capture_output=True
            )
            if result.returncode != 0:
                print(f"{name}: {result.stderr.decode('utf-8', 'replace').strip()}", file=sys.stderr)
                failures += 1
    print(f"{checked} shell blocks checked, {failures} problem(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
