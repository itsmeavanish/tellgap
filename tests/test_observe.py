"""The observation model: selection, scope and representations."""
from __future__ import annotations

import pytest

from tellgap.analysis import load_analysis
from tellgap.observe import AnalysisError, features, load_selection, make_observations, selects

from conftest import capture, spans

WORKFLOW = load_selection({"type": "workflow", "workflow": [{"root_name": ["checkout"]}], "slot_attribute": "slot"})


def checkout(trace_id: str, slot: str | None = None, *, inventory: bool = False, status: str = "OK") -> list:
    root = ("frontend", "checkout", status, None, {"slot": slot} if slot else {})
    specs = [root, ("checkout", "process", "OK", 0), ("payment", "charge", "OK", 1)]
    if inventory:
        specs.append(("checkout", "inventory", "OK", 0))
    return spans(trace_id, *specs)


def test_selection_is_evaluated_on_the_unfiltered_capture():
    # 'inventory' is what the workflow condition looks for; no policy has run yet.
    selected = checkout("t", inventory=True)
    assert selects(tuple(selected), load_selection({"type": "workflow", "workflow": [{"contains": {"name": ["inventory"]}}]}))
    assert not selects(tuple(checkout("u")), load_selection({"type": "workflow", "workflow": [{"contains": {"name": ["inventory"]}}]}))


def test_root_name_and_root_status_conditions():
    selection = load_selection({"type": "workflow", "workflow": [{"root_name": ["checkout"]}, {"root_status": ["ERROR"]}]})
    assert selects(tuple(checkout("t", status="ERROR")), selection)
    assert not selects(tuple(checkout("t")), selection)


def test_contains_status_and_symptom_selection():
    symptom = load_selection(
        {
            "type": "symptom",
            "workflow": [{"root_name": ["checkout"]}],
            "symptom": [{"contains_status": {"service": ["payment"], "status": ["ERROR"]}}],
        }
    )
    failing = spans("t", ("frontend", "checkout", "ERROR", None), ("payment", "charge", "ERROR", 0))
    passing = spans("u", ("frontend", "checkout", "ERROR", None), ("payment", "charge", "OK", 0))
    assert selects(tuple(failing), symptom)
    assert not selects(tuple(passing), symptom)
    # Under workflow selection the same trace is an observation: selection type is a choice, not a fact.
    assert selects(tuple(passing), load_selection({"type": "workflow", "workflow": [{"root_name": ["checkout"]}]}))


@pytest.mark.parametrize(
    "document, message",
    [
        ({"type": "metric"}, "selection.type"),
        ({"workflow": [{"nope": 1}]}, "unknown condition"),
        ({"workflow": [{"root_name": "x", "root_status": "y"}]}, "exactly one key"),
        ({"workflow": "checkout"}, "expected a list"),
        ({"slot_attribute": 3}, "slot_attribute"),
    ],
)
def test_selection_errors_are_named(document, message):
    with pytest.raises(AnalysisError, match=message):
        load_selection(document)


def test_roots_are_spans_whose_parent_is_absent():
    orphan = spans("t", ("a", "root", "OK", None), ("b", "orphan", "OK", 5))
    selection = load_selection({"type": "workflow", "workflow": [{"root_name": ["orphan"]}]})
    assert selects(tuple(orphan), selection)


def test_observations_freeze_unfiltered_spans_and_read_the_slot():
    built = capture("s", "c", [checkout("t", "cart-7"), checkout("u")])
    observations = make_observations(built, WORKFLOW)
    assert [(o.trace_id, o.slot) for o in observations] == [("t", "cart-7"), ("u", None)]
    assert all(len(o.spans) == 3 for o in observations)
    assert observations[0].failure_class == "s" and observations[0].capture_id == "c"


def test_traces_outside_the_workflow_are_not_observations():
    built = capture("s", "c", [checkout("t"), spans("u", ("frontend", "login", "OK", None))])
    assert [o.trace_id for o in make_observations(built, WORKFLOW)] == ["t"]


def test_k0_counts_k0p_presence_k1_counts_by_status():
    trace = spans(
        "t",
        ("payment", "retry", "UNSET", None),
        ("payment", "retry", "UNSET", None),
        ("payment", "retry", "ERROR", None),
        ("payment", "retry", "ERROR", None),
    )
    assert features(trace, "K0") == (("payment/retry", 4),)
    assert features(trace, "K0p") == (("payment/retry", 1),)
    assert features(trace, "K1") == (("payment/retry[ERROR]", 2), ("payment/retry[UNSET]", 2))


def test_k3_counts_parent_to_child_edges_and_marks_missing_parents():
    trace = spans("t", ("a", "root", "OK", None), ("b", "child", "OK", 0), ("c", "orphan", "OK", 9), ("a", "root", "OK", 0))
    assert features(trace, "K3") == (
        ("?/? -> c/orphan", 1),
        ("ROOT -> a/root", 1),
        ("a/root -> a/root", 1),
        ("a/root -> b/child", 1),
    )


def test_empty_observation_has_no_evidence_and_unknown_representation_is_an_error():
    assert features([], "K1") == ()
    with pytest.raises(AnalysisError, match="representation"):
        features([], "K9")


def test_analysis_defaults_and_validation():
    assert load_analysis(None).to_json() == {
        "scope": "trace",
        "selection": {"type": "workflow", "workflow": [], "symptom": [], "slot_attribute": None},
        "representation": "K1",
        "required_repeats": 1,
    }
    for document, message in [
        ({"scope": "service"}, "scope"),
        ({"representation": "K9"}, "representation"),
        ({"required_repeats": 0}, "required_repeats"),
        ({"required_repeats": True}, "required_repeats"),
        ({"mystery": 1}, "unknown field"),
    ]:
        with pytest.raises(AnalysisError, match=message):
            load_analysis(document)
