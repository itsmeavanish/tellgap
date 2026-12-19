"""The record model and the OTLP/JSON reader."""
from __future__ import annotations

import json

import pytest

from tellgap.ingest import IngestError, parse_export, read_otlp
from tellgap.model import Span

from conftest import spans


def export(*spans: dict, service: str = "checkout") -> dict:
    return {
        "resourceSpans": [
            {
                "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": service}}]},
                "scopeSpans": [{"scope": {"name": "test"}, "spans": list(spans)}],
            }
        ]
    }


def raw(**overrides) -> dict:
    span = {
        "traceId": "a" * 32,
        "spanId": "b" * 16,
        "parentSpanId": "",
        "name": "checkout",
        "kind": 2,
        "status": {"code": 2},
        "attributes": [{"key": "http.method", "value": {"stringValue": "POST"}}],
        "startTimeUnixNano": "1",
        "endTimeUnixNano": "2",
    }
    span.update(overrides)
    return span


def test_numeric_kind_and_status_map_to_names():
    (span,) = parse_export(export(raw()))
    assert (span.kind, span.status) == ("SERVER", "ERROR")
    assert span.attributes == (("http.method", "POST"),)


@pytest.mark.parametrize("code, expected", [("STATUS_CODE_UNSET", "UNSET"), ("STATUS_CODE_OK", "OK"), (0, "UNSET"), (1, "OK"), (2, "ERROR")])
def test_status_by_name_or_number(tmp_path, code, expected):
    (span,) = parse_export(export(raw(status={"code": code})))
    assert span.status == expected


def test_kind_by_name_is_normalised():
    (span,) = parse_export(export(raw(kind="SPAN_KIND_CONSUMER")))
    assert span.kind == "CONSUMER"


def test_missing_kind_and_status_default_to_unspecified_and_unset():
    (span,) = parse_export(export(raw(kind=None, status=None)))
    assert (span.kind, span.status) == ("UNSPECIFIED", "UNSET")


def test_unknown_status_and_kind_are_errors():
    with pytest.raises(IngestError):
        parse_export(export(raw(status={"code": 7})))
    with pytest.raises(IngestError):
        parse_export(export(raw(kind=True)))


def test_span_without_ids_is_an_error():
    with pytest.raises(IngestError, match="traceId"):
        parse_export(export(raw(traceId="")))
    with pytest.raises(IngestError, match="traceId"):
        parse_export(export(raw(spanId="")))


def test_service_defaults_to_unknown_and_attributes_are_sorted():
    doc = export(raw(attributes=[{"key": "b", "value": {"intValue": 2}}, {"key": "a", "value": {"boolValue": True}}]))
    doc["resourceSpans"][0]["resource"] = {}
    (span,) = parse_export(doc)
    assert span.service == "unknown"
    assert span.attributes == (("a", "true"), ("b", "2"))


def test_any_value_shapes_render_deterministically():
    attributes = [
        {"key": "bytes", "value": {"bytesValue": "AAA="}},
        {"key": "array", "value": {"arrayValue": {"values": [{"stringValue": "x"}]}}},
        {"key": "empty", "value": {}},
    ]
    (span,) = parse_export(export(raw(attributes=attributes)))
    assert dict(span.attributes) == {
        "bytes": "[bytes]",
        "array": '{"arrayValue":{"values":[{"stringValue":"x"}]}}',
        "empty": "{}",
    }


def test_json_file_holds_one_export_or_a_list(tmp_path):
    one = tmp_path / "one.json"
    one.write_text(json.dumps(export(raw())), encoding="utf-8")
    assert len(read_otlp(one)) == 1
    many = tmp_path / "many.json"
    many.write_text(json.dumps([export(raw()), export(raw())]), encoding="utf-8")
    assert len(read_otlp(many)) == 2


def test_jsonl_holds_one_export_per_line_and_reports_the_bad_line(tmp_path):
    path = tmp_path / "spans.jsonl"
    lines = [json.dumps(export(raw())), "", json.dumps(export(raw())), "{"]
    path.write_text("\n".join(lines), encoding="utf-8")
    with pytest.raises(ValueError):
        read_otlp(path)
    path.write_text("\n".join(lines[:3]), encoding="utf-8")
    assert len(read_otlp(path)) == 2


def test_not_an_export_is_an_error():
    with pytest.raises(IngestError, match="resourceSpans"):
        parse_export({"metrics": []})


def test_span_attribute_lookup_and_replacement():
    span = spans("t", ("a", "b", "UNSET", None, {"k": "v", "j": "i"}))[0]
    assert span.attribute("k") == "v"
    assert span.attribute("missing") is None
    replaced = span.replace_attributes([("z", "1"), ("a", "2")])
    assert replaced.attributes == (("a", "2"), ("z", "1"))
    assert replaced.name == "b" and replaced.span_id == span.span_id
    assert isinstance(replaced, Span)


@pytest.mark.parametrize("field", ["traceId", "spanId"])
def test_an_all_zero_id_is_rejected_as_the_collector_treats_it_as_absent(field):
    # OTLP prints an all-zero id as absent; the Collector emitted such a span with no trace id.
    with pytest.raises(IngestError, match="usable traceId or spanId"):
        parse_export(export(raw(**{field: "0" * 32})))
    with pytest.raises(IngestError, match="usable traceId or spanId"):
        parse_export(export(raw(**{field: "00000000000000000000000000000000"})))
    (span,) = parse_export(export(raw(parentSpanId="0" * 16)))
    assert span.parent_span_id == ""  # an all-zero parent is a root


def test_non_string_attribute_values_are_remembered():
    (span,) = parse_export(
        export(raw(attributes=[{"key": "a", "value": {"stringValue": "x"}}, {"key": "b", "value": {"intValue": 2}}]))
    )
    assert span.typed == ("b",) and dict(span.attributes) == {"a": "x", "b": "2"}
    assert span.replace_attributes([("c", "1")]).typed == ("b",)
    assert span.replace_attributes([("c", "1")], typed=[]).typed == ()
