"""The teleprompter for the ninety-second recording runs the storyboard it claims to."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "demo" / "ninety_seconds.py"


def run(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--auto", *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def test_every_beat_runs_and_the_exit_codes_are_the_ones_the_storyboard_states():
    completed = run()
    assert completed.returncode == 0, completed.stderr
    out = completed.stdout
    assert [line for line in out.splitlines() if line.startswith("BEAT ")] == [
        "BEAT 1 OF 7: THE PROBLEM",
        "BEAT 2 OF 7: THE CHANGE",
        "BEAT 3 OF 7: THE CHECK FAILS",
        "BEAT 4 OF 7: A COST CUT THAT LOSES NOTHING PASSES",
        "BEAT 5 OF 7: THE SAME CHECK ON REAL SPANS",
        "BEAT 6 OF 7: IT RUNS ON PULL REQUESTS",
        "BEAT 7 OF 7: THE SCOPE",
    ]
    assert [line for line in out.splitlines() if line.startswith("exit code")] == ["exit code 1", "exit code 0"]
    assert "UNEXPECTED" not in out
    # Without a recorded corpus the real-data beat says that it was skipped, and keeps the count.
    assert "(Skipped: pass --real-corpus DIR.)" in out
    said = " ".join(out.split())  # the lines to say are wrapped to the screen width
    assert said.endswith("SAY: A pass means no collision on this corpus. A fail is a reproducible witness.")


def test_a_corpus_given_for_the_real_beat_is_run_and_its_command_line_holds_no_scratch_path():
    # The committed toy corpus stands in for a recorded one: the check runs on whatever it is given.
    completed = run("--real-corpus", str(ROOT / "examples" / "corpus"))
    assert completed.returncode == 0, completed.stderr
    out = completed.stdout
    assert "Skipped" not in out and out.count("exit code 1") == 2
    assert "$ tellgap check <real corpus> --base empty.json --candidate drop-payment-and-edge.json" in out
    assert "Temp" not in out and "tellgap-demo-" not in out


def test_a_later_start_skips_the_earlier_beats():
    completed = run("--from-beat", "7")
    assert completed.returncode == 0, completed.stderr
    assert "BEAT 7 OF 7" in completed.stdout and "BEAT 1 OF 7" not in completed.stdout and "exit code" not in completed.stdout
