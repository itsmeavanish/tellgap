"""Enforcement: the mapping a CI wrapper applies to a TellGap exit code."""
from __future__ import annotations

import pytest

from tellgap import cli
from tellgap.enforce import enforce


@pytest.mark.parametrize("code, expected", [(0, ("pass", 0)), (1, ("fail", 1)), (2, ("input_error", 1))])
def test_exit_codes_map_to_job_results(code, expected):
    assert enforce(code) == expected


def test_insufficient_evidence_warns_by_default_and_fails_in_strict_mode():
    assert enforce(3) == ("warn", 0)
    assert enforce(3, "fail") == ("fail", 1)


def test_unknown_codes_and_modes_are_rejected():
    with pytest.raises(ValueError, match="not a tellgap exit code"):
        enforce(9)
    with pytest.raises(ValueError, match="on_insufficient"):
        enforce(3, "ignore")


def test_the_command_prints_workflow_commands(capsys):
    assert cli.main(["enforce", "--exit-code", "3", "--message", "see the summary"]) == 0
    out = capsys.readouterr().out
    assert "::warning::tellgap: warn (exit code 3). see the summary" in out
    assert "outcome=warn" in out
    assert cli.main(["enforce", "--exit-code", "1"]) == 1
    captured = capsys.readouterr()
    assert "::error::tellgap: fail (exit code 1)." in captured.err
    assert "outcome=fail" in captured.out
    assert cli.main(["enforce", "--exit-code", "0"]) == 0
    assert "outcome=pass" in capsys.readouterr().out
