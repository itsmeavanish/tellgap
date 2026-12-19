"""Translate a TellGap policy into OpenTelemetry Collector configuration.

One processor per rule, in order. ``drop_spans`` becomes a ``filter`` processor
on traces; the two attribute rules become ``transform`` statements. This
translation is the bridge conformance is run over: TellGap evaluates the policy,
the Collector evaluates this configuration, and the two outputs are compared
record by record (``run.py``).

Only string attribute values are translated. TellGap matches attributes by their
rendered string, the Collector by typed value, so the two agree only where the
recorded values are strings.
"""
from __future__ import annotations

import itertools
from typing import Any

from tellgap.policy import Policy

KINDS = {
    "UNSPECIFIED": "SPAN_KIND_UNSPECIFIED",
    "INTERNAL": "SPAN_KIND_INTERNAL",
    "SERVER": "SPAN_KIND_SERVER",
    "CLIENT": "SPAN_KIND_CLIENT",
    "PRODUCER": "SPAN_KIND_PRODUCER",
    "CONSUMER": "SPAN_KIND_CONSUMER",
}
STATUSES = {"UNSET": "STATUS_CODE_UNSET", "OK": "STATUS_CODE_OK", "ERROR": "STATUS_CODE_ERROR"}


def ottl_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def alternatives(when: dict[str, Any]) -> list[str]:
    """The rule's ``when`` as OTTL conditions, any of which holding means the rule matches.

    Every field must hold, and within a field any listed value. The Collector's
    condition language has no membership test, so each combination of one value
    per field becomes its own condition. The filter processor ORs its conditions,
    and repeating a transform statement per condition is equivalent.
    """
    fields = []
    if "service" in when:
        fields.append([f'resource.attributes["service.name"] == {ottl_string(v)}' for v in when["service"]])
    if "name" in when:
        fields.append([f"name == {ottl_string(v)}" for v in when["name"]])
    if "kind" in when:
        unknown = [k for k in when["kind"] if k not in KINDS]
        if unknown:
            raise ValueError(f"kind {unknown[0]!r} has no Collector equivalent")
        fields.append([f"kind == {KINDS[k]}" for k in when["kind"]])
    if "status" in when:
        unknown = [s for s in when["status"] if s not in STATUSES]
        if unknown:
            raise ValueError(f"status {unknown[0]!r} has no Collector equivalent")
        fields.append([f"status.code == {STATUSES[s]}" for s in when["status"]])
    for key, value in sorted(when.get("attributes", {}).items()):
        fields.append([f"attributes[{ottl_string(key)}] == {ottl_string(value)}"])
    if not fields:
        return ["true"]
    return [" and ".join(combo) for combo in itertools.product(*fields)]


def processors(policy: Policy, error_mode: str = "ignore") -> list[dict[str, Any]]:
    """One processor per rule, named by position so rule ids never reach the configuration."""
    if error_mode not in ("ignore", "silent", "propagate"):
        raise ValueError(f"error_mode must be ignore, silent or propagate, got {error_mode!r}")
    out = []
    for index, rule in enumerate(policy.rules):
        conditions = alternatives(rule.when)
        if rule.kind == "drop_spans":
            out.append({"name": f"filter/r{index}", "kind": "filter", "error_mode": error_mode, "statements": conditions})
            continue
        if rule.kind == "drop_attribute":
            statement = f"delete_key(attributes, {ottl_string(rule.attribute)})"
        else:
            statement = f"set(attributes[{ottl_string(rule.attribute)}], {ottl_string(rule.replacement)})"
        statements = (
            [statement] if conditions == ["true"] else [f"{statement} where {where}" for where in conditions]
        )
        out.append({"name": f"transform/r{index}", "kind": "transform", "error_mode": error_mode, "statements": statements})
    return out


def _scalar(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def config_text(processors_: list[dict[str, Any]], sink_port: int) -> str:
    """A complete Collector configuration, written by hand so the run needs only the standard library."""
    lines = [
        "receivers:",
        "  otlp:",
        "    protocols:",
        "      http:",
        "        endpoint: 0.0.0.0:4318",
        "exporters:",
        "  otlphttp/sink:",
        f"    endpoint: http://host.docker.internal:{sink_port}",
        "    encoding: json",
        "    retry_on_failure:",
        "      enabled: false",
        "    sending_queue:",
        "      enabled: false",
        "processors:",
        "  batch:",
        "    timeout: 200ms",
        "    send_batch_size: 1024",
    ]
    for processor in processors_:
        lines.append(f"  {processor['name']}:")
        lines.append(f"    error_mode: {processor['error_mode']}")
        if processor["kind"] == "filter":
            lines += ["    traces:", "      span:"] + [f"        - {_scalar(s)}" for s in processor["statements"]]
        else:
            lines += ["    trace_statements:", "      - context: span", "        statements:"] + [
                f"          - {_scalar(s)}" for s in processor["statements"]
            ]
    names = ["batch"] + [processor["name"] for processor in processors_]
    lines += [
        "service:",
        "  pipelines:",
        "    traces:",
        "      receivers: [otlp]",
        f"      processors: [{', '.join(names)}]",
        "      exporters: [otlphttp/sink]",
        "",
    ]
    return "\n".join(lines)
