"""Policies: validation, ordered record-local application, restoration, counted edits."""
from __future__ import annotations

import random

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tellgap.model import Span
from tellgap.policy import (
    Policy,
    PolicyError,
    apply,
    apply_counted,
    interactions,
    load_policy,
    load_rule,
    matches,
    restoring,
)

from conftest import policy, spans

DROP = {"id": "d", "kind": "drop_spans", "when": {"name": ["retry"]}}
MASK = {"id": "m", "kind": "mask_attribute", "when": {"name": ["charge"]}, "attribute": "token", "replacement": "***"}
SCRUB = {"id": "s", "kind": "drop_attribute", "when": {"service": ["payment"]}, "attribute": "secret"}


def test_rules_are_validated_strictly():
    for rule, message in [
        ({"kind": "drop_spans"}, "'id'"),
        ({"id": "x", "kind": "sample"}, "kind must be one of"),
        ({"id": "x", "kind": "drop_spans", "when": {"trace_id": "a"}}, "unknown 'when' field"),
        ({"id": "x", "kind": "drop_attribute", "when": {}}, "needs a string 'attribute'"),
        ({"id": "x", "kind": "mask_attribute", "when": {}, "attribute": "a"}, "needs a string 'replacement'"),
        ({"id": "x", "kind": "drop_attribute", "when": {}, "attribute": "a", "replacement": "r"}, "takes no 'replacement'"),
        ({"id": "x", "kind": "drop_spans", "when": {}, "attribute": "a"}, "takes no 'attribute' or 'replacement'"),
    ]:
        with pytest.raises(PolicyError, match=message):
            load_rule(rule, "rule")
    with pytest.raises(PolicyError, match="unique"):
        load_policy({"rules": [DROP, dict(DROP)]})
    with pytest.raises(PolicyError, match="unknown field"):
        load_policy({"rules": [], "sampling": 0.1})
    with pytest.raises(PolicyError, match="schema_version"):
        load_policy({"schema_version": "2.0", "rules": []})


def test_when_values_may_be_a_scalar_or_a_list_and_match_fields_are_or_choices():
    span = spans("t", ("payment", "retry", "ERROR", None, {"attempt": "2", "secret": "x"}))[0]
    assert matches(span, {"name": ["retry"]})
    assert matches(span, {"name": "retry", "status": ["ERROR", "UNSET"]})
    assert not matches(span, {"service": ["checkout"]})
    assert matches(span, {"attributes": {"attempt": "2"}})
    assert not matches(span, {"attributes": {"attempt": "1"}})
    assert matches(span, {})


def test_rules_apply_in_order_and_are_record_local():
    trace = spans(
        "t",
        ("payment", "charge", "OK", None, {"token": "abc", "secret": "s"}),
        ("payment", "retry", "OK", None),
        ("email", "send", "OK", None),
    )
    out = apply(policy(MASK, DROP, SCRUB), trace)
    assert [s.name for s in out] == ["charge", "send"]
    assert dict(out[0].attributes) == {"token": "***"}
    assert out[0].span_id == trace[0].span_id and out[0].name == "charge"


def test_identity_of_a_rule_is_its_meaning_not_its_id():
    renamed = dict(DROP, id="another-name")
    assert load_rule(renamed, "r").canonical() == load_rule(DROP, "r").canonical()
    assert load_rule(dict(DROP, when={"name": ["other"]}), "r").canonical() != load_rule(DROP, "r").canonical()
    # Choice order and list-versus-scalar do not change the meaning.
    assert load_rule(dict(DROP, when={"name": ["b", "a"]}), "r").canonical() == load_rule(
        dict(DROP, when={"name": ["a", "b"]}), "r"
    ).canonical()


def test_restoring_removes_rules_by_meaning():
    base = policy(MASK)
    candidate = policy(MASK, DROP, dict(DROP, id="duplicate-meaning"))
    assert [r.id for r in restoring(candidate, base.rules).rules] == ["d", "duplicate-meaning"]
    assert [r.id for r in restoring(candidate, [load_rule(dict(DROP, id="z"), "r")]).rules] == ["m"]


def test_interactions_are_detected_only_when_a_later_rule_reads_what_an_earlier_one_changes():
    assert interactions(policy(MASK, {"id": "l", "kind": "drop_spans", "when": {"attributes": {"token": "***"}}}))
    assert not interactions(policy({"id": "l", "kind": "drop_spans", "when": {"attributes": {"token": "x"}}}, MASK))
    assert not interactions(policy(MASK, DROP))


def test_counted_edits_count_spans_attributes_and_masks_once_each():
    trace = spans(
        "t",
        ("payment", "charge", "OK", None, {"token": "abc", "secret": "s"}),
        ("payment", "retry", "OK", None),
        ("payment", "retry", "OK", None),
    )
    assert apply_counted(policy(DROP), trace) == (trace[:1], 2)
    assert apply_counted(policy(MASK), trace)[1] == 1
    # Masking a value with itself changes nothing.
    same = dict(MASK, replacement="abc")
    assert apply_counted(policy(same), trace)[1] == 0
    assert apply_counted(policy(SCRUB), trace)[1] == 1


@st.composite
def trace_stategies(draw):
    services = draw(st.lists(st.sampled_from(["payment", "email", "frontend"]), min_size=1, max_size=6))
    return spans(
        "t",
        *[
            (
                service,
                draw(st.sampled_from(["charge", "retry", "send"])),
                draw(st.sampled_from(["OK", "ERROR", "UNSET"])),
                None if index == 0 else draw(st.integers(0, index - 1)),
                {"attempt": draw(st.sampled_from(["1", "2"]))},
            )
            for index, service in enumerate(services)
        ],
    )


@given(trace=trace_stategies(), seed=st.integers(0, 2**32 - 1))
@settings(max_examples=200)
def test_application_is_record_local_so_input_order_only_reorders_output(trace, seed):
    rules = [DROP, MASK, SCRUB]
    shuffled = list(trace)
    random.Random(seed).shuffle(shuffled)
    left = sorted(apply(policy(*rules), trace), key=lambda s: s.span_id)
    right = sorted(apply(policy(*rules), shuffled), key=lambda s: s.span_id)
    assert left == right


@given(trace=trace_stategies())
@settings(max_examples=200)
def test_applying_a_policy_twice_changes_nothing_more(trace):
    once = apply(policy(DROP, MASK, SCRUB), trace)
    assert apply(policy(DROP, MASK, SCRUB), once) == once


@given(trace=trace_stategies())
@settings(max_examples=200)
def test_dropping_is_idempotent_and_never_invents_spans(trace):
    out = apply(policy(DROP), trace)
    assert all(span in trace for span in out)
    assert apply(policy(DROP), out) == out


def test_policy_is_a_plain_immutable_sequence():
    rules = policy(DROP).rules
    assert isinstance(rules, tuple) and all(isinstance(r.id, str) for r in rules)
    assert Policy(rules).by_id() == {"d": rules[0]}


def test_masking_turns_a_typed_value_into_a_string():
    from tellgap.model import Span

    span = Span("t", "1" * 16, "", "payment", "charge", "INTERNAL", "OK", (("attempt", "1"),), typed=("attempt",))
    (masked,) = apply(policy(MASK), [span])
    assert masked.attribute("token") == "***" and masked.typed == ("attempt",)
    rule = {"id": "m", "kind": "mask_attribute", "when": {}, "attribute": "attempt", "replacement": "x"}
    (masked,) = apply(policy(rule), [span])
    assert masked.typed == () and masked.attribute("attempt") == "x"
