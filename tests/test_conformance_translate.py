"""The translation of a TellGap policy into Collector configuration.

Conformance (``conformance/run.py``) compares TellGap's evaluation with the
Collector running this translation, so the translation is tested on its own here.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from tellgap.policy import load_policy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "conformance"))

import translate  # noqa: E402

DROP = {
    "id": "drop",
    "kind": "drop_spans",
    "when": {"service": ["a", "b"], "name": ["x"], "kind": ["CLIENT"], "status": ["ERROR"], "attributes": {"k": "v"}},
}


def test_each_field_becomes_an_equality_and_a_list_becomes_alternatives():
    (processor,) = translate.processors(load_policy({"rules": [DROP]}))
    assert (processor["name"], processor["kind"], processor["error_mode"]) == ("filter/r0", "filter", "ignore")
    tail = ' and name == "x" and kind == SPAN_KIND_CLIENT and status.code == STATUS_CODE_ERROR and attributes["k"] == "v"'
    assert processor["statements"] == [
        f'resource.attributes["service.name"] == "a"{tail}',
        f'resource.attributes["service.name"] == "b"{tail}',
    ]


def test_attribute_rules_become_transform_statements_and_rules_keep_their_order():
    policy = load_policy(
        {
            "rules": [
                {"id": "m", "kind": "mask_attribute", "when": {"name": ["call"]}, "attribute": "token", "replacement": "***"},
                {"id": "d", "kind": "drop_attribute", "when": {}, "attribute": "secret"},
                {"id": "x", "kind": "drop_spans", "when": {"name": ["call"]}},
            ]
        }
    )
    first, second, third = translate.processors(policy, "propagate")
    assert (first["name"], first["kind"], first["error_mode"]) == ("transform/r0", "transform", "propagate")
    assert first["statements"] == ['set(attributes["token"], "***") where name == "call"']
    assert second["statements"] == ['delete_key(attributes, "secret")']  # no condition, so no where clause
    assert (third["kind"], third["statements"]) == ("filter", ['name == "call"'])


def test_no_condition_is_true_and_unknown_names_are_refused():
    assert translate.alternatives({}) == ["true"]
    with pytest.raises(ValueError, match="kind"):
        translate.alternatives({"kind": ["KIND_9"]})
    with pytest.raises(ValueError, match="status"):
        translate.alternatives({"status": ["MAYBE"]})
    with pytest.raises(ValueError, match="error_mode"):
        translate.processors(load_policy({"rules": [DROP]}), "drop")


def test_configuration_text_keeps_processors_in_rule_order_and_quotes_conditions():
    policy = load_policy({"rules": [DROP, {"id": "x", "kind": "drop_spans", "when": {"name": ["it's"]}}]})
    text = translate.config_text(translate.processors(policy, "silent"), 14318)
    assert "      processors: [batch, filter/r0, filter/r1]" in text
    assert "    error_mode: silent" in text
    assert "        - 'name == \"it''s\"'" in text  # a quote inside a condition survives as a doubled quote
    assert "    endpoint: http://host.docker.internal:14318" in text
    assert text.count("error_mode:") == 2


def test_quotes_and_backslashes_in_values_are_escaped():
    assert translate.ottl_string('a"b\\c') == '"a\\"b\\\\c"'
