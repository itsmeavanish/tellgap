"""The observation model: which traces are observations, and what evidence each one carries.

Three choices are kept apart on purpose. *Scope* fixes what one observation is (a
trace). *Selection* fixes which traces are compared; it is evaluated on the
unfiltered capture, never on what a policy left behind. *Representation* fixes
the evidence keys. Identity and timing fields never become evidence.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from .model import Span

REPRESENTATIONS = ("K0", "K0p", "K1", "K3")
SCOPES = ("trace",)
MISSING_PARENT = "?/?"

#: A feature vector: sorted ``(key, count)`` pairs. Hashable, order-free, comparable.
Vector = tuple[tuple[str, int], ...]


class AnalysisError(ValueError):
    """The analysis configuration is not one TellGap understands."""


@dataclass(frozen=True, slots=True)
class Observation:
    """One selected trace. ``spans`` are the unfiltered spans, frozen before any policy runs."""

    capture_id: str
    scenario_id: str
    failure_class: str
    role: str
    trace_id: str
    slot: str | None
    spans: tuple[Span, ...]


def _choices(value: Any) -> list[str]:
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    return [str(value)]


def _matches_span(span: Span, spec: Any, where: str) -> bool:
    if not isinstance(spec, Mapping):
        raise AnalysisError(f"{where}: expected an object of span fields")
    unknown = set(spec) - {"service", "name", "kind", "attributes"}
    if unknown:
        raise AnalysisError(f"{where}: unknown span field {sorted(unknown)[0]!r}")
    for field in ("service", "name", "kind"):
        if field in spec and getattr(span, field) not in _choices(spec[field]):
            return False
    for key, expected in (spec.get("attributes") or {}).items():
        if span.attribute(str(key)) != str(expected):
            return False
    return True


def _roots(spans: Iterable[Span]) -> list[Span]:
    spans = tuple(spans)
    present = {span.span_id for span in spans}
    return [span for span in spans if not span.parent_span_id or span.parent_span_id not in present]


CONDITIONS = ("root_name", "root_status", "contains", "contains_status")


def _load_conditions(items: Any, where: str) -> tuple:
    if items is None:
        return ()
    if not isinstance(items, (list, tuple)):
        raise AnalysisError(f"{where}: expected a list of conditions")
    out = []
    for condition in items:
        if not isinstance(condition, Mapping) or len(condition) != 1:
            raise AnalysisError(f"{where}: each condition must be an object with exactly one key")
        key = next(iter(condition))
        if key not in CONDITIONS:
            raise AnalysisError(f"{where}: unknown condition {key!r}")
        if key in ("contains", "contains_status") and not isinstance(condition[key], Mapping):
            raise AnalysisError(f"{where}: condition {key!r} needs an object")
        out.append((key, condition[key]))
    return tuple(out)


@dataclass(frozen=True)
class Selection:
    type: str
    workflow: tuple
    symptom: tuple
    slot_attribute: str | None


def load_selection(obj: Mapping[str, Any]) -> Selection:
    if not isinstance(obj, Mapping):
        raise AnalysisError("selection: expected an object")
    kind = obj.get("type", "workflow")
    if kind not in ("workflow", "symptom"):
        raise AnalysisError(f"selection.type: expected 'workflow' or 'symptom', got {kind!r}")
    slot = obj.get("slot_attribute")
    if slot is not None and not isinstance(slot, str):
        raise AnalysisError("selection.slot_attribute: expected a string")
    return Selection(
        kind,
        _load_conditions(obj.get("workflow"), "selection.workflow"),
        _load_conditions(obj.get("symptom"), "selection.symptom"),
        slot,
    )


def _holds(spans: tuple[Span, ...], roots: list[Span], condition: tuple, where: str) -> bool:
    key, value = condition
    if key == "root_name":
        return any(root.name in _choices(value) for root in roots)
    if key == "root_status":
        return any(root.status in _choices(value) for root in roots)
    if key == "contains":
        return any(_matches_span(span, value, where) for span in spans)
    spec = dict(value)
    status = spec.pop("status", None)
    return any(
        span.status in _choices(status) and _matches_span(span, spec, where) for span in spans
    )


def selects(spans: tuple[Span, ...], selection: Selection) -> bool:
    """Decide on the *unfiltered* spans whether a trace is an observation."""
    roots = _roots(spans)
    if not all(_holds(spans, roots, c, "selection.workflow") for c in selection.workflow):
        return False
    if selection.type == "symptom":
        return all(_holds(spans, roots, c, "selection.symptom") for c in selection.symptom)
    return True


def group_traces(spans: Iterable[Span]) -> dict[str, list[Span]]:
    traces: dict[str, list[Span]] = {}
    for span in spans:
        traces.setdefault(span.trace_id, []).append(span)
    return traces


def make_observations(capture, selection: Selection) -> list[Observation]:
    """Freeze observation membership for one capture, before any policy is applied."""
    out: list[Observation] = []
    for trace_id, spans in group_traces(capture.spans).items():
        frozen = tuple(spans)
        if not selects(frozen, selection):
            continue
        slot = None
        if selection.slot_attribute:
            for root in _roots(frozen):
                value = root.attribute(selection.slot_attribute)
                if value is not None:
                    slot = value
                    break
        manifest = capture.manifest["identity"]
        out.append(
            Observation(
                capture_id=capture.capture_id,
                scenario_id=capture.scenario_id,
                failure_class=manifest["failure_class"],
                role=manifest["role"],
                trace_id=trace_id,
                slot=slot,
                spans=frozen,
            )
        )
    return out


def features(spans: Iterable[Span], representation: str) -> Vector:
    """The evidence keys of one observation. An observation with no spans has the empty vector."""
    if representation not in REPRESENTATIONS:
        raise AnalysisError(f"representation: expected one of {REPRESENTATIONS}, got {representation!r}")
    spans = tuple(spans)
    counts: Counter[str] = Counter()
    if representation == "K3":
        by_id = {span.span_id: span for span in spans}
        for span in spans:
            parent = by_id.get(span.parent_span_id) if span.parent_span_id else None
            if parent:
                head = f"{parent.service}/{parent.name}"
            else:
                head = MISSING_PARENT if span.parent_span_id else "ROOT"
            counts[f"{head} -> {span.service}/{span.name}"] += 1
    else:
        for span in spans:
            label = f"{span.service}/{span.name}"
            if representation == "K0":
                counts[label] += 1
            elif representation == "K0p":
                counts[label] = 1
            else:
                counts[f"{label}[{span.status}]"] += 1
    return tuple(sorted(counts.items()))
