"""The analysis configuration: how a capture is turned into compared evidence.

It names the scope (what one observation is), the selection (which traces are
observations), the representation (which keys are evidence) and how many
executions must agree before a comparison counts. None of it is inferred from
the corpus: the corpus records facts, the analysis records choices.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .observe import REPRESENTATIONS, SCOPES, AnalysisError, Selection, load_selection

DEFAULTS: Mapping[str, Any] = {
    "scope": "trace",
    "selection": {"type": "workflow"},
    "representation": "K1",
    "required_repeats": 1,
}


@dataclass(frozen=True)
class Analysis:
    scope: str = "trace"
    selection: Selection = field(default_factory=lambda: Selection("workflow", (), (), None))
    representation: str = "K1"
    required_repeats: int = 1

    def to_json(self) -> dict[str, Any]:
        return {
            "scope": self.scope,
            "selection": {
                "type": self.selection.type,
                "workflow": [{key: value} for key, value in self.selection.workflow],
                "symptom": [{key: value} for key, value in self.selection.symptom],
                "slot_attribute": self.selection.slot_attribute,
            },
            "representation": self.representation,
            "required_repeats": self.required_repeats,
        }


def load_analysis(obj: Mapping[str, Any] | None) -> Analysis:
    """Validate an analysis document; ``None`` gives the defaults."""
    if obj is None:
        return Analysis(selection=load_selection(DEFAULTS["selection"]))
    if not isinstance(obj, Mapping):
        raise AnalysisError("analysis: expected an object")
    unknown = set(obj) - set(DEFAULTS)
    if unknown:
        raise AnalysisError(f"analysis: unknown field {sorted(unknown)[0]!r}")
    scope = obj.get("scope", DEFAULTS["scope"])
    if scope not in SCOPES:
        raise AnalysisError(f"analysis.scope: TellGap supports {SCOPES}, got {scope!r}")
    representation = obj.get("representation", DEFAULTS["representation"])
    if representation not in REPRESENTATIONS:
        raise AnalysisError(
            f"analysis.representation: expected one of {REPRESENTATIONS}, got {representation!r}"
        )
    repeats = obj.get("required_repeats", DEFAULTS["required_repeats"])
    if isinstance(repeats, bool) or not isinstance(repeats, int) or repeats < 1:
        raise AnalysisError("analysis.required_repeats: expected an integer of at least 1")
    return Analysis(
        scope=scope,
        selection=load_selection(obj.get("selection", DEFAULTS["selection"])),
        representation=representation,
        required_repeats=repeats,
    )
