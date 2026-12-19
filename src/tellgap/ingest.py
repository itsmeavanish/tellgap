"""Read OTLP/JSON traces into the record model."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Mapping

from .model import STATUS_CODES, Span

KIND_CODES = {
    0: "UNSPECIFIED",
    1: "INTERNAL",
    2: "SERVER",
    3: "CLIENT",
    4: "PRODUCER",
    5: "CONSUMER",
}


class IngestError(ValueError):
    """The telemetry file is not shaped like OTLP/JSON traces."""


def _value(value: Any) -> str:
    """Render an OTLP AnyValue as a plain string, deterministically."""
    if value is None:
        return ""
    if not isinstance(value, Mapping):
        return "true" if value is True else "false" if value is False else str(value)
    for key in ("stringValue", "boolValue", "intValue", "doubleValue"):
        if key in value:
            inner = value[key]
            if isinstance(inner, bool):
                return "true" if inner else "false"
            return str(inner)
    if "bytesValue" in value:
        return "[bytes]"
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _attributes(items: Any) -> tuple[tuple[str, str], ...]:
    out: list[tuple[str, str]] = []
    for item in items or []:
        if not isinstance(item, Mapping) or "key" not in item:
            raise IngestError(f"malformed attribute {item!r}")
        out.append((str(item["key"]), _value(item.get("value"))))
    return tuple(sorted(out))


def _typed(items: Any) -> tuple[str, ...]:
    """Keys of attributes whose value is not a string in the record."""
    out = []
    for item in items or []:
        value = item.get("value") if isinstance(item, Mapping) else None
        if not isinstance(value, Mapping) or "stringValue" not in value:
            out.append(str(item.get("key")))
    return tuple(sorted(set(out)))


def _status(code: Any) -> str:
    if code in (None, ""):
        return "UNSET"
    try:
        key = int(code) if isinstance(code, int) or (isinstance(code, str) and code.isdigit()) else code
    except ValueError:
        key = code
    if key in STATUS_CODES:
        return STATUS_CODES[key]
    raise IngestError(f"unknown span status code {code!r}")


def _kind(kind: Any) -> str:
    if kind in (None, ""):
        return "UNSPECIFIED"
    if isinstance(kind, bool):
        raise IngestError(f"unknown span kind {kind!r}")
    if isinstance(kind, int):
        return KIND_CODES.get(kind, f"KIND_{kind}")
    text = str(kind)
    return text[len("SPAN_KIND_") :] if text.startswith("SPAN_KIND_") else text


def _is_zero(identifier: str) -> bool:
    return set(identifier.lower()) == {"0"}


def _parent(value: Any) -> str:
    """An absent or all-zero parent id means a root."""
    text = str(value or "")
    return "" if _is_zero(text) else text


def _span(raw: Any, service: str, source: str) -> Span:
    if not isinstance(raw, Mapping):
        raise IngestError(f"{source}: span is not an object")
    trace_id, span_id = str(raw.get("traceId") or ""), str(raw.get("spanId") or "")
    # OTLP prints an all-zero id as absent. Such an id identifies nothing: every
    # span with one would be grouped into a single trace.
    if not trace_id or not span_id or _is_zero(trace_id) or _is_zero(span_id):
        raise IngestError(f"{source}: span without a usable traceId or spanId ({trace_id!r}, {span_id!r})")
    status = raw.get("status") or {}
    code = status.get("code") if isinstance(status, Mapping) else None
    return Span(
        trace_id=str(trace_id),
        span_id=str(span_id),
        parent_span_id=_parent(raw.get("parentSpanId")),
        service=service,
        name=str(raw.get("name") or ""),
        kind=_kind(raw.get("kind")),
        status=_status(code),
        attributes=_attributes(raw.get("attributes")),
        start_time=str(raw.get("startTimeUnixNano") or ""),
        end_time=str(raw.get("endTimeUnixNano") or ""),
        typed=_typed(raw.get("attributes")),
    )


def parse_export(doc: Any, source: str = "<input>") -> list[Span]:
    """Parse one OTLP/JSON Traces export object into spans."""
    if not isinstance(doc, Mapping) or not isinstance(doc.get("resourceSpans"), list):
        raise IngestError(f"{source}: expected an OTLP/JSON object with a 'resourceSpans' list")
    spans: list[Span] = []
    for resource in doc["resourceSpans"]:
        if not isinstance(resource, Mapping):
            raise IngestError(f"{source}: resourceSpans entry is not an object")
        attributes = dict(_attributes((resource.get("resource") or {}).get("attributes")))
        service = attributes.get("service.name") or "unknown"
        for scope in resource.get("scopeSpans") or []:
            for raw in scope.get("spans") or []:
                spans.append(_span(raw, service, source))
    return spans


def read_otlp(path: Path) -> list[Span]:
    """Read a ``.json`` (one export, or a list of exports) or ``.jsonl`` (one export per line) file."""
    text = path.read_text(encoding="utf-8")
    spans: list[Span] = []
    if path.suffix == ".jsonl":
        for number, line in enumerate(text.splitlines(), start=1):
            if line.strip():
                spans.extend(parse_export(json.loads(line), f"{path.name}:{number}"))
    else:
        doc = json.loads(text)
        for export in doc if isinstance(doc, list) else [doc]:
            spans.extend(parse_export(export, path.name))
    return spans
