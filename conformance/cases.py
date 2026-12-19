"""The conformance cases: records and the policies applied to them.

Every case sends the same records through TellGap and through the Collector and
compares what comes out. ``verified`` marks the cases that make up the
conformance-verified subset. The rest are probes: they record how the two
differ, and nothing may rely on them.
"""
from __future__ import annotations

from typing import Any

from tellgap.fixtures.toy_checkout import SCENARIOS, checkout_trace


def toy_records() -> list[dict[str, Any]]:
    """Two checkouts of each toy scenario: about eighty spans with string attributes."""
    return [checkout_trace(scenario, ordinal) for scenario in SCENARIOS for ordinal in (0, 1)]


def export(service: str, spans: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "resourceSpans": [
            {
                "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": service}}]},
                "scopeSpans": [{"scope": {"name": "conformance"}, "spans": spans}],
            }
        ]
    }


def span(trace: str, index: int, name: str, attributes: list[tuple[str, dict]]) -> dict[str, Any]:
    return {
        "traceId": trace.ljust(32, "0"),
        "spanId": f"{index:016x}",
        "parentSpanId": "",
        "name": name,
        "kind": 3,
        "startTimeUnixNano": "1",
        "endTimeUnixNano": "2",
        "status": {"code": 1},
        "attributes": [{"key": key, "value": value} for key, value in attributes],
    }


def token_records() -> list[dict[str, Any]]:
    """A span carrying a ``token`` and one without: for rules where one reads what another writes."""
    return [
        export(
            "payment",
            [
                span("a1", 1, "call", [("token", {"stringValue": "abc"})]),
                span("a2", 2, "call", [("token", {"stringValue": "abc"})]),
                span("a3", 3, "other", [("token", {"stringValue": "abc"})]),
            ],
        )
    ]


def typed_records() -> list[dict[str, Any]]:
    """A probe: an integer and a boolean attribute, which TellGap renders as strings."""
    return [export("payment", [span("b1", 1, "typed", [("attempt", {"intValue": 1}), ("flag", {"boolValue": True})])])]


def drop(rule_id: str, when: dict[str, Any]) -> dict[str, Any]:
    return {"id": rule_id, "kind": "drop_spans", "when": when}


MASK_TOKEN = {
    "id": "mask-token",
    "kind": "mask_attribute",
    "when": {"name": ["call"]},
    "attribute": "token",
    "replacement": "***",
}
DROP_MASKED = {"id": "drop-masked", "kind": "drop_spans", "when": {"attributes": {"token": "***"}}}

CASES: list[dict[str, Any]] = [
    {"id": "identity", "verified": True, "records": toy_records(), "policy": {"rules": []},
     "note": "No rules. The Collector pipeline itself must not change a record."},
    {"id": "drop_by_service", "verified": True, "records": toy_records(),
     "policy": {"rules": [drop("d", {"service": ["payment"]})]}, "note": "service.name"},
    {"id": "drop_by_name", "verified": True, "records": toy_records(),
     "policy": {"rules": [drop("d", {"name": ["retry"]})]}, "note": "span name"},
    {"id": "drop_by_name_list", "verified": True, "records": toy_records(),
     "policy": {"rules": [drop("d", {"name": ["checkout", "send"]})]}, "note": "a list of names"},
    {"id": "drop_by_kind", "verified": True, "records": toy_records(),
     "policy": {"rules": [drop("d", {"kind": ["CLIENT"]})]}, "note": "span kind"},
    {"id": "drop_by_status", "verified": True, "records": toy_records(),
     "policy": {"rules": [drop("d", {"status": ["ERROR"]})]}, "note": "status code"},
    {"id": "drop_by_several_fields", "verified": True, "records": toy_records(),
     "policy": {"rules": [drop("d", {"service": ["payment"], "name": ["provider-call"], "status": ["ERROR"], "kind": ["CLIENT"]})]},
     "note": "service, name, status and kind together", "error_modes": ["ignore", "silent", "propagate"]},
    {"id": "drop_by_attribute", "verified": True, "records": toy_records(),
     "policy": {"rules": [drop("d", {"attributes": {"payment.method": "card"}})]},
     "note": "an attribute every matching span has"},
    {"id": "drop_by_attribute_absent_on_some", "verified": True, "records": toy_records(),
     "policy": {"rules": [drop("d", {"attributes": {"breaker.state": "open"}})]},
     "note": "an attribute only one span in the corpus has"},
    {"id": "drop_everything", "verified": True, "records": toy_records(),
     "policy": {"rules": [drop("d", {})]}, "note": "no condition"},
    {"id": "drop_attribute", "verified": True, "records": toy_records(),
     "policy": {"rules": [{"id": "d", "kind": "drop_attribute", "when": {"service": ["payment"]}, "attribute": "payment.method"}]},
     "note": "delete_key on matching spans"},
    {"id": "drop_attribute_reads_itself", "verified": True, "records": toy_records(),
     "policy": {"rules": [{"id": "d", "kind": "drop_attribute", "when": {"attributes": {"tellgap.slot": "checkout-1"}}, "attribute": "tellgap.slot"}]},
     "note": "the where clause reads the attribute it deletes"},
    {"id": "mask_attribute", "verified": True, "records": toy_records(),
     "policy": {"rules": [{"id": "m", "kind": "mask_attribute", "when": {"name": ["provider-call"]}, "attribute": "http.status_code", "replacement": "***"}]},
     "note": "set on matching spans"},
    {"id": "mask_attribute_absent", "verified": True, "records": toy_records(),
     "policy": {"rules": [{"id": "m", "kind": "mask_attribute", "when": {"name": ["send"]}, "attribute": "not.there", "replacement": "***"}]},
     "note": "set creates the attribute"},
    {"id": "mask_then_drop", "verified": True, "records": token_records(),
     "policy": {"rules": [MASK_TOKEN, DROP_MASKED]},
     "note": "the second rule reads what the first wrote"},
    {"id": "drop_then_mask", "verified": True, "records": token_records(),
     "policy": {"rules": [DROP_MASKED, MASK_TOKEN]},
     "note": "the same two rules in the other order"},
    {"id": "probe_typed_attribute", "verified": False, "records": typed_records(),
     "policy": {"rules": [drop("d", {"attributes": {"attempt": "1"}})]},
     "note": "PROBE: the attribute is an integer. TellGap renders it as the string 1 and matches; "
             "the Collector compares typed values. Run under every error mode",
     "error_modes": ["ignore", "silent", "propagate"]},
    {"id": "probe_erroring_condition", "verified": False, "records": typed_records(),
     "policy": {"rules": []},
     "raw_conditions": ['attributes["flag"][0] == "1"'],
     "note": "PROBE: a Collector condition that indexes a boolean. No TellGap policy expresses it. "
             "Shows what each error mode does with a condition that errors",
     "error_modes": ["ignore", "silent", "propagate"]},
]


def cases() -> list[dict[str, Any]]:
    out = []
    for case in CASES:
        entry = dict(case)
        entry.setdefault("error_modes", ["ignore"])
        out.append(entry)
    return out
