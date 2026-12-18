"""Shared builders for in-memory corpora, so tests state scenarios in a few lines."""
from __future__ import annotations

from pathlib import Path

from tellgap.analysis import Analysis
from tellgap.compare import Engine
from tellgap.corpus import Capture, Corpus
from tellgap.model import Span
from tellgap.observe import Selection
from tellgap.policy import Policy, load_policy


def spans(trace_id: str, *specs) -> list[Span]:
    """One trace. Each spec is ``(service, name, status, parent_index_or_None[, attributes])``."""
    out = []
    for index, spec in enumerate(specs):
        service, name, status, parent = spec[:4]
        attributes = spec[4] if len(spec) > 4 else {}
        out.append(
            Span(
                trace_id,
                f"{index:016x}",
                "" if parent is None else f"{parent:016x}",
                service,
                name,
                "INTERNAL",
                status,
                tuple(sorted(attributes.items())),
            )
        )
    return out


def manifest(
    scenario: str,
    capture_id: str,
    *,
    role: str,
    failure_class: str,
    symptom: str,
    complete: bool = True,
    operations: int | None = None,
    aligned: int | None = None,
    corpus_id: str = "test",
) -> dict:
    operations = 1 if operations is None else operations
    return {
        "schema_version": "1.0",
        "identity": {
            "corpus_id": corpus_id,
            "capture_id": capture_id,
            "scenario_id": scenario,
            "failure_class": failure_class,
            "role": role,
        },
        "workflow": {"name": "checkout", "symptom": symptom},
        "provenance": {"source": "synthetic"},
        "ground_truth": {
            "verified_by": "test builder (constructed, not observed)",
            "outcomes": {"attempted": operations, "succeeded": operations, "failed": 0},
        },
        "capture": {"format": "otlp_json", "path": "spans.json", "sha256": None},
        "quality": {
            "expected_operations": operations,
            "aligned_operations": operations if aligned is None else aligned,
            "capture_complete": complete,
        },
        "sensitivity": {"classification": "synthetic"},
    }


def capture(
    scenario: str,
    capture_id: str,
    traces,
    *,
    role: str = "fault",
    failure_class: str | None = None,
    symptom: str = "checkout_error",
    complete: bool = True,
    operations: int | None = None,
) -> Capture:
    return Capture(
        scenario_id=scenario,
        capture_id=capture_id,
        manifest=manifest(
            scenario,
            capture_id,
            role=role,
            failure_class=failure_class or scenario,
            symptom=symptom,
            complete=complete,
            operations=operations if operations is not None else len(traces),
        ),
        spans=tuple(span for trace in traces for span in trace),
        path=Path(capture_id),
        digest=capture_id,
        declared_digest=None,
    )


def corpus(*captures: Capture) -> Corpus:
    return Corpus("test", list(captures), Path("."))


def engine(built: Corpus, representation: str = "K1", repeats: int = 1, selection=None) -> Engine:
    return Engine(
        built,
        Analysis("trace", selection or Selection("workflow", (), (), None), representation, repeats),
    )


def policy(*rules: dict) -> Policy:
    return load_policy({"rules": list(rules)})


DROP_RETRY = {"id": "drop-retry", "kind": "drop_spans", "when": {"name": ["retry"]}}
DROP_EMAIL = {"id": "drop-email", "kind": "drop_spans", "when": {"service": ["email"]}}


def trace_ok(trace_id: str) -> list[Span]:
    return spans(
        trace_id,
        ("frontend", "checkout", "OK", None),
        ("payment", "charge", "OK", 0),
        ("email", "send", "UNSET", 0),
    )


def trace_card(trace_id: str) -> list[Span]:
    return spans(
        trace_id,
        ("frontend", "checkout", "ERROR", None),
        ("payment", "charge", "ERROR", 0),
        ("email", "send", "UNSET", 0),
    )


def trace_down(trace_id: str) -> list[Span]:
    return spans(
        trace_id,
        ("frontend", "checkout", "ERROR", None),
        ("payment", "charge", "ERROR", 0),
        ("email", "send", "UNSET", 0),
        ("payment", "retry", "UNSET", 1),
    )


def standard() -> Corpus:
    """Three classes: a healthy checkout, a declined card, a provider outage that retries."""
    return corpus(
        capture("ok", "c-ok", [trace_ok("1")], role="healthy", symptom="checkout_ok"),
        capture("card", "c-card", [trace_card("2")]),
        capture("down", "c-down", [trace_down("3")]),
    )


def pair(result: dict, left: str, right: str) -> dict:
    for entry in result["comparisons"]:
        if {entry["left"], entry["right"]} == {left, right}:
            return entry
    raise AssertionError(f"no comparison between {left} and {right}")
