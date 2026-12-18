"""Enforcement: how a TellGap exit code becomes a pass, a warning or a failed job.

The comparison itself only reports. This mapping is what a CI wrapper applies,
kept in one place so the GitHub Action and any other wrapper agree.
"""
from __future__ import annotations

ON_INSUFFICIENT = ("warn", "fail")

OUTCOMES = {0: "pass", 1: "fail", 2: "input_error", 3: "insufficient_evidence"}


def enforce(exit_code: int, on_insufficient: str = "warn") -> tuple[str, int]:
    """Return ``(outcome, process exit code)`` for a TellGap exit code.

    0 passes, 1 fails, 2 (input error) always fails, 3 warns by default and
    fails when ``on_insufficient`` is ``"fail"``.
    """
    if on_insufficient not in ON_INSUFFICIENT:
        raise ValueError(f"on_insufficient must be one of {ON_INSUFFICIENT}, got {on_insufficient!r}")
    if exit_code not in OUTCOMES:
        raise ValueError(f"not a tellgap exit code: {exit_code!r}")
    if exit_code == 3:
        return ("warn", 0) if on_insufficient == "warn" else ("fail", 1)
    return OUTCOMES[exit_code], 0 if exit_code == 0 else 1
