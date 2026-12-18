"""A deterministic toy: a checkout whose payment provider can fail in four ways.

Everything here is fixed: the same call always writes the same bytes, so the
committed example corpus can be regenerated and compared. It exists to show a
regression with a witness and a repair in a few dozen spans, not to resemble
any real system.
"""
from __future__ import annotations

import hashlib
import itertools
from pathlib import Path
from typing import Any

from ..documents import dump_json

CORPUS_ID = "toy-checkout"
WORKFLOW = "checkout"
SYMPTOM = "checkout_error"
SLOT_ATTRIBUTE = "tellgap.slot"

SCENARIOS = ("healthy", "payment_failure", "payment_unreachable", "provider_busy", "provider_down")

ROOT_CAUSE = {
    "healthy": None,
    "payment_failure": "payment",
    "payment_unreachable": "payment-provider",
    "provider_busy": "payment-provider",
    "provider_down": "payment-provider",
}
DEPENDENCY = {
    "healthy": None,
    "payment_failure": "payment",
    "payment_unreachable": "payment-provider",
    "provider_busy": "payment-provider",
    "provider_down": "payment-provider",
}
DECLINE = {"payment_failure"}
OUTAGE = ("payment_unreachable", "provider_busy", "provider_down")

SERVER, INTERNAL, CLIENT = 2, 1, 3
UNSET, OK, ERROR = 0, 1, 2

ANALYSIS: dict[str, Any] = {
    "scope": "trace",
    "selection": {"type": "workflow", "workflow": [{"root_name": ["checkout"]}], "slot_attribute": SLOT_ATTRIBUTE},
    "representation": "K1",
    "required_repeats": 1,
}

BASELINE: dict[str, Any] = {
    "schema_version": "1.0",
    "rules": [
        {"id": "drop-health-probes", "kind": "drop_spans", "when": {"name": ["health"]}},
    ],
}

#: The regression the demo is about: one rule, one lost distinction.
DROP_PROVIDER_CALL: dict[str, Any] = {
    "schema_version": "1.0",
    "rules": BASELINE["rules"]
    + [{"id": "drop-provider-call", "kind": "drop_spans", "when": {"service": ["payment"], "name": ["provider-call"]}}],
}

#: Two rules that only work together: giving back either one alone fixes nothing.
DROP_PROVIDER_AND_RETRIES: dict[str, Any] = {
    "schema_version": "1.0",
    "rules": DROP_PROVIDER_CALL["rules"]
    + [{"id": "drop-retries", "kind": "drop_spans", "when": {"name": ["retry"]}}],
}

#: A change that loses nothing TellGap compares: unaffected.
DROP_EMAIL: dict[str, Any] = {
    "schema_version": "1.0",
    "rules": BASELINE["rules"]
    + [{"id": "drop-email", "kind": "drop_spans", "when": {"service": ["email"]}}],
}

#: Masking changes a value, not which spans exist: unaffected under K1.
MASK_PROVIDER_STATUS: dict[str, Any] = {
    "schema_version": "1.0",
    "rules": BASELINE["rules"]
    + [
        {
            "id": "mask-provider-status",
            "kind": "mask_attribute",
            "when": {"name": ["provider-call"]},
            "attribute": "http.status_code",
            "replacement": "***",
        }
    ],
}

#: Two rules that drop the same spans. Their costs do not add up.
OVERLAPPING_DROPS: dict[str, Any] = {
    "schema_version": "1.0",
    "rules": BASELINE["rules"]
    + [
        {"id": "drop-provider-call", "kind": "drop_spans", "when": {"name": ["provider-call"]}},
        {"id": "drop-payment-clients", "kind": "drop_spans", "when": {"service": ["payment"], "kind": ["CLIENT"]}},
    ],
}

#: The file a repository keeps next to its telemetry configuration. Equal to the baseline
#: so that a pull request can change it and the repository's own check can judge the change.
COLLECTOR = {"schema_version": "1.0", "rules": list(BASELINE["rules"])}

POLICIES = {
    "baseline.json": BASELINE,
    "collector.json": COLLECTOR,
    "drop-provider-call.json": DROP_PROVIDER_CALL,
    "drop-provider-and-retries.json": DROP_PROVIDER_AND_RETRIES,
    "drop-email.json": DROP_EMAIL,
    "mask-provider-status.json": MASK_PROVIDER_STATUS,
    "overlapping-drops.json": OVERLAPPING_DROPS,
}


def checkout_trace(scenario: str, ordinal: int, execution: int = 0, retries: int = 3) -> dict[str, Any]:
    """One checkout as an OTLP/JSON export. ``ordinal`` varies a span no comparison depends on."""
    fault = scenario != "healthy"
    trace_id = f"{SCENARIOS.index(scenario):02x}{execution:02x}{ordinal:02x}".ljust(32, "0")
    spans: dict[str, list[dict[str, Any]]] = {}
    ids = itertools.count(1)
    clock = itertools.count(1_000_000_000_000_000_000, 5_000_000)

    def add(service: str, name: str, kind: int, status: int, parent: str = "", attributes=()) -> str:
        span_id = f"{next(ids):016x}"
        start = next(clock)
        spans.setdefault(service, []).append(
            {
                "traceId": trace_id,
                "spanId": span_id,
                "parentSpanId": parent,
                "name": name,
                "kind": kind,
                "startTimeUnixNano": str(start),
                "endTimeUnixNano": str(start + 1_000_000),
                "attributes": [{"key": key, "value": {"stringValue": value}} for key, value in attributes],
                "status": {"code": status},
            }
        )
        return span_id

    root = add(
        "frontend",
        "checkout",
        SERVER,
        ERROR if fault else OK,
        attributes=[(SLOT_ATTRIBUTE, f"checkout-{ordinal}"), ("user.type", "account" if ordinal else "guest")],
    )
    process = add("checkout", "process", INTERNAL, OK, root, [("http.method", "POST")])
    charge = add("payment", "charge", INTERNAL, ERROR if fault else OK, process, [("payment.method", "card")])
    declined = scenario in DECLINE
    add(
        "payment",
        "provider-call",
        CLIENT,
        ERROR if scenario in OUTAGE else OK,
        charge,
        [("http.status_code", "402" if declined else "503" if scenario in OUTAGE else "200")],
    )
    for attempt in range(retries if scenario == "provider_busy" else 0):
        add("payment", "retry", INTERNAL, UNSET, charge, [("retry.attempt", str(attempt + 1))])
    if scenario == "provider_down":
        add("payment", "circuit-open", INTERNAL, UNSET, charge, [("breaker.state", "open")])
    add("email", "send", CLIENT, UNSET, process, [("email.kind", "receipt")])
    if ordinal != 1:
        add("checkout", "inventory-check", INTERNAL, OK, root)
    return {
        "resourceSpans": [
            {
                "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": service}}]},
                "scopeSpans": [{"scope": {"name": "toy"}, "spans": group}],
            }
            for service, group in sorted(spans.items())
        ]
    }


def manifest(scenario: str, capture_id: str, digest: str | None, operations: int, aligned: int | None = None) -> dict[str, Any]:
    aligned = operations if aligned is None else aligned
    return {
        "schema_version": "1.0",
        "identity": {
            "corpus_id": CORPUS_ID,
            "capture_id": capture_id,
            "scenario_id": scenario,
            "failure_class": scenario,
            "role": "healthy" if scenario == "healthy" else "fault",
        },
        "workflow": {"name": WORKFLOW, "symptom": "checkout_ok" if scenario == "healthy" else SYMPTOM},
        "provenance": {
            "source": "synthetic",
            "workload_digest": hashlib.sha256(scenario.encode()).hexdigest(),
            "fault_configuration_digest": hashlib.sha256(scenario.encode()).hexdigest(),
            "probe_version": "toy-checkout/1",
        },
        "ground_truth": {
            "verified_by": "toy generator (constructed, not observed)",
            "root_cause_component": ROOT_CAUSE[scenario],
            "affected_dependency": DEPENDENCY[scenario],
            "outcomes": {
                "attempted": operations,
                "succeeded": 0 if scenario != "healthy" else operations,
                "failed": operations if scenario != "healthy" else 0,
            },
        },
        "capture": {"format": "otlp_json", "path": "spans.json", "sha256": digest},
        "quality": {"expected_operations": operations, "aligned_operations": aligned, "capture_complete": aligned == operations},
        "sensitivity": {"classification": "synthetic"},
    }


def _write_capture(
    root: Path,
    scenario: str,
    capture_id: str,
    exports: list[dict],
    manifest_overrides=None,
    aligned: int | None = None,
) -> dict[str, Any]:
    operations = len(exports)
    document = exports[0] if len(exports) == 1 else exports
    data = dump_json(document).encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    entry = manifest(scenario, capture_id, digest, operations, aligned)
    if manifest_overrides:
        _override(entry, manifest_overrides)
    directory = root / scenario / capture_id
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "spans.json").write_bytes(data)
    (directory / "manifest.json").write_bytes(dump_json(entry).encode("utf-8"))
    return entry


def _override(target: dict[str, Any], changes: dict[str, Any]) -> None:
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _override(target[key], value)
        else:
            target[key] = value


def write_corpus(
    root: Path, variant: str = "stable", executions: int = 1, checkouts: int = 3
) -> dict[str, Any]:
    """Write the toy corpus. ``unstable`` breaks repeatability, ``incomplete`` marks a capture incomplete.

    ``checkouts`` is how many checkout traces each capture holds.
    """
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    captures: list[dict[str, Any]] = []
    directories: list[str] = []
    for scenario in SCENARIOS:
        runs = executions if variant != "incomplete" else 1
        for execution in range(runs):
            capture_id = f"{scenario}-run-{execution + 1}"
            ordinals, aligned = tuple(range(checkouts)), checkouts
            if variant == "incomplete" and scenario == "provider_busy":
                ordinals = tuple(o for o in range(checkouts) if o != checkouts // 2)
                aligned = len(ordinals)
            retries = 3
            if variant == "unstable" and scenario == "provider_busy" and execution == 1:
                retries = 2
            exports = [checkout_trace(scenario, ordinal, execution, retries) for ordinal in ordinals]
            overrides = None
            if aligned != checkouts:
                overrides = {
                    "quality": {
                        "expected_operations": checkouts,
                        "aligned_operations": aligned,
                        "capture_complete": False,
                    },
                    "ground_truth": {"outcomes": {"attempted": checkouts, "succeeded": 0, "failed": aligned}},
                }
            captures.append(_write_capture(root, scenario, capture_id, exports, overrides, aligned))
            directories.append(f"{scenario}/{capture_id}")
    analysis = dict(ANALYSIS)
    if variant == "unstable":
        analysis["required_repeats"] = 2
    (root / "corpus.json").write_bytes(
        dump_json({"corpus_id": CORPUS_ID, "variant": variant, "captures": directories}).encode("utf-8")
    )
    (root / "analysis.json").write_bytes(dump_json(analysis).encode("utf-8"))
    return {"captures": directories, "analysis": analysis}


def write_policies(directory: Path) -> list[str]:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for name, policy in POLICIES.items():
        (directory / name).write_bytes(dump_json(policy).encode("utf-8"))
    return sorted(POLICIES)
