"""The deterministic comparison: verdicts, witnesses, the repeatability screen and exit codes."""
from __future__ import annotations

import json
import random

from hypothesis import given, settings
from hypothesis import strategies as st

from tellgap.compare import (
    EXIT_INSUFFICIENT,
    EXIT_OK,
    EXIT_REGRESSION,
    audit_exit_code,
    check_exit_code,
)
from tellgap.observe import features, load_selection
from tellgap.policy import apply

from conftest import (
    DROP_EMAIL,
    DROP_RETRY,
    capture,
    corpus,
    engine,
    pair,
    policy,
    spans,
    standard,
    trace_card,
    trace_down,
    trace_ok,
)

NOTHING = policy()
CARD_AND_DOWN = [
    ["email/send[UNSET]", 1],
    ["frontend/checkout[ERROR]", 1],
    ["payment/charge[ERROR]", 1],
]


def test_classes_that_stay_apart_are_unaffected():
    result = engine(standard()).evaluate(NOTHING, policy(DROP_EMAIL))
    assert {c["verdict"] for c in result["comparisons"]} == {"unaffected"}
    assert check_exit_code(result) == EXIT_OK
    assert result["coverage"]["blocking_comparisons"] == 3


def test_losing_the_only_difference_is_a_regression_with_a_witness():
    result = engine(standard()).evaluate(NOTHING, policy(DROP_RETRY))
    entry = pair(result, "card", "down")
    assert (entry["verdict"], entry["type"], entry["blocking"]) == ("regression", "discrimination", True)
    assert (entry["baseline_distinct"], entry["candidate_distinct"]) == (True, False)
    witness = entry["witnesses"]
    assert witness["count"] == 1
    shown = witness["shown"][0]
    assert shown["id"] == "W1"
    assert shown["shared_vector"] == CARD_AND_DOWN
    assert shown["baseline_difference"] == {"left_only": [], "right_only": [["payment/retry[UNSET]", 1]]}
    assert shown["left"]["baseline_vector"] == CARD_AND_DOWN
    assert (shown["left"]["scenario"], shown["right"]["scenario"]) == ("card", "down")
    assert entry["collision_fraction"] == {"left": 1.0, "right": 1.0}
    # Both baseline vectors stop separating: the card's is now shared, the outage's no longer exists.
    assert entry["separating_vectors"]["lost_count"] == 2
    assert entry["separating_vectors"]["candidate"] == 0
    assert check_exit_code(result) == EXIT_REGRESSION


def test_pairs_with_different_symptoms_are_informational_and_never_block():
    built = corpus(
        capture("ok", "o", [trace_ok("1")], role="healthy", symptom="checkout_ok"),
        capture("card", "c", [trace_card("2")], symptom="card_error"),
        capture("down", "d", [trace_down("3")], symptom="provider_error"),
    )
    result = engine(built).evaluate(NOTHING, policy(DROP_RETRY))
    entry = pair(result, "card", "down")
    assert (entry["type"], entry["blocking"], entry["verdict"]) == ("informational", False, "regression")
    assert check_exit_code(result) == EXIT_OK


def test_a_corpus_with_nothing_blocking_cannot_pass():
    built = corpus(
        capture("card", "c", [trace_card("2")], symptom="card_error"),
        capture("down", "d", [trace_down("3")], symptom="provider_error"),
    )
    assert check_exit_code(engine(built).evaluate(NOTHING, policy(DROP_EMAIL))) == EXIT_INSUFFICIENT


def test_a_pair_the_baseline_could_not_separate_is_not_a_regression():
    built = standard()
    resolved = engine(built).evaluate(policy(DROP_RETRY), NOTHING)
    assert pair(resolved, "card", "down")["verdict"] == "resolved"
    assert check_exit_code(resolved) == EXIT_OK
    persistent = engine(built).evaluate(policy(DROP_RETRY), policy(DROP_RETRY))
    entry = pair(persistent, "card", "down")
    assert (entry["verdict"], entry["baseline_distinct"], entry["candidate_distinct"]) == ("persistent", False, False)
    assert "witnesses" in entry  # still shown: the corpus itself cannot tell these apart
    assert check_exit_code(persistent) == EXIT_OK
    assert audit_exit_code(persistent) == EXIT_REGRESSION


def test_nothing_distinct_at_baseline_is_insufficient_evidence():
    built = corpus(
        capture("card", "c", [trace_card("1")]),
        capture("down", "d", [trace_card("2")]),
    )
    result = engine(built).evaluate(NOTHING, policy(DROP_EMAIL))
    assert {c["verdict"] for c in result["comparisons"]} == {"persistent"}
    assert check_exit_code(result) == EXIT_INSUFFICIENT


def unstable() -> tuple:
    """Two executions per class; the two executions of 'down' retry a different number of times."""
    twice = spans(
        "c",
        ("frontend", "checkout", "ERROR", None),
        ("payment", "charge", "ERROR", 0),
        ("email", "send", "UNSET", 0),
        ("payment", "retry", "UNSET", 1),
        ("payment", "retry", "UNSET", 1),
    )
    return corpus(
        capture("card", "c1", [trace_card("a")]),
        capture("card", "c2", [trace_card("a")]),
        capture("down", "d1", [trace_down("b")]),
        capture("down", "d2", [twice]),
    )


def test_an_unstable_scenario_makes_its_comparisons_unevaluable():
    built = unstable()
    result = engine(built, repeats=2).evaluate(NOTHING, policy(DROP_EMAIL))
    assert result["screen"]["baseline"]["down"]["reasons"] == ["unstable"]
    assert result["screen"]["baseline"]["down"]["distinct_evidence_multisets"] == 2
    entry = pair(result, "card", "down")
    assert entry["verdict"] == "unevaluable"
    assert entry["unevaluable"] == [
        {"view": "baseline", "scenario": "down", "reasons": ["unstable"]},
        {"view": "candidate", "scenario": "down", "reasons": ["unstable"]},
    ]
    assert check_exit_code(result) == EXIT_INSUFFICIENT
    # Both views drop the retries, so the evidence that varies is not evidence.
    stable = engine(built, repeats=2).evaluate(policy(DROP_RETRY), policy(DROP_RETRY))
    assert pair(stable, "card", "down")["verdict"] == "persistent"
    # Unstable in one view only is still unevaluable.
    one_view = engine(built, repeats=2).evaluate(policy(DROP_RETRY), NOTHING)
    assert pair(one_view, "card", "down")["verdict"] == "unevaluable"


def test_under_repeated_incomplete_and_empty_scenarios_are_unevaluable():
    single = engine(standard(), repeats=2).evaluate(NOTHING, NOTHING)
    assert all(s["reasons"] == ["under_repeated"] for s in single["screen"]["baseline"].values())
    assert check_exit_code(single) == EXIT_INSUFFICIENT

    marked = corpus(
        capture("ok", "o", [trace_ok("1")], role="healthy", symptom="checkout_ok", complete=False),
        capture("card", "c", [trace_card("2")]),
        capture("down", "d", [trace_down("3")]),
    )
    result = engine(marked).evaluate(NOTHING, NOTHING)
    assert result["screen"]["baseline"]["ok"]["reasons"] == ["incomplete"]
    assert pair(result, "ok", "card")["verdict"] == "unevaluable"
    assert pair(result, "card", "down")["verdict"] == "unaffected"
    assert check_exit_code(result) == EXIT_INSUFFICIENT

    logins = corpus(
        capture("card", "c", [spans("1", ("frontend", "login", "OK", None))]),
        capture("down", "d", [trace_down("3")]),
    )
    only_checkouts = engine(
        logins, selection=load_selection({"type": "workflow", "workflow": [{"root_name": ["checkout"]}]})
    )
    screened = only_checkouts.evaluate(NOTHING, NOTHING)
    assert screened["screen"]["baseline"]["card"]["reasons"] == ["no_observations"]
    assert screened["screen"]["baseline"]["card"]["observations_per_capture"] == [0]
    assert screened["screen"]["baseline"]["down"]["observations_per_capture"] == [1]
    assert pair(screened, "card", "down")["verdict"] == "unevaluable"


def test_a_witness_outranks_missing_evidence_elsewhere():
    marked = corpus(
        capture("ok", "o", [trace_ok("1")], role="healthy", symptom="checkout_ok", complete=False),
        capture("card", "c", [trace_card("2")]),
        capture("down", "d", [trace_down("3")]),
    )
    result = engine(marked).evaluate(NOTHING, policy(DROP_RETRY))
    assert pair(result, "ok", "card")["verdict"] == "unevaluable"
    assert pair(result, "card", "down")["verdict"] == "regression"
    assert check_exit_code(result) == EXIT_REGRESSION


def test_slots_and_trace_ids_never_decide_distinctness():
    def slotted(trace_id, name, slot):
        return spans(trace_id, ("a", name, "OK", None, {"slot": slot}))

    # Slot s1 carries 'x' on the left and 'y' on the right; slot s2 the other way round.
    built = corpus(
        capture("left", "l", [slotted("1", "x", "s1"), slotted("2", "y", "s2")], operations=2),
        capture("right", "r", [slotted("3", "y", "s1"), slotted("4", "x", "s2")], operations=2),
    )
    result = engine(built).evaluate(NOTHING, NOTHING)
    entry = pair(result, "left", "right")
    assert entry["verdict"] == "persistent"
    assert entry["witnesses"]["count"] == 2


def test_identity_is_withheld_unless_asked_for():
    hidden = pair(engine(standard()).evaluate(NOTHING, policy(DROP_RETRY)), "card", "down")["witnesses"]["shown"][0]
    assert "trace_id" not in hidden["left"] and "slot" not in hidden["right"]
    revealed = pair(
        engine(standard()).evaluate(NOTHING, policy(DROP_RETRY), reveal_identity=True), "card", "down"
    )["witnesses"]["shown"][0]
    assert revealed["left"]["trace_id"] == "2" and revealed["left"]["slot"] is None


def test_dropping_everything_collides_on_the_empty_vector():
    everything = policy({"id": "everything", "kind": "drop_spans", "when": {}})
    result = engine(standard()).evaluate(NOTHING, everything)
    assert all(c["verdict"] == "regression" for c in result["comparisons"])
    entry = pair(result, "card", "down")
    assert entry["witnesses"]["shown"][0]["shared_vector"] == []
    assert entry["separating_vectors"]["candidate"] == 0
    assert check_exit_code(result) == EXIT_REGRESSION


def test_collision_fraction_counts_per_class():
    with_fraud_check = spans(
        "4",
        ("frontend", "checkout", "ERROR", None),
        ("payment", "charge", "ERROR", 0),
        ("email", "send", "UNSET", 0),
        ("payment", "fraud-check", "OK", 0),
    )
    built = corpus(
        capture("card", "c", [trace_card("1"), trace_card("2"), with_fraud_check], operations=3),
        capture("down", "d", [trace_down("3")]),
    )
    entry = pair(engine(built).evaluate(NOTHING, policy(DROP_RETRY)), "card", "down")
    assert entry["collision_fraction"] == {"left": 0.6667, "right": 1.0}
    assert entry["witnesses"]["count"] == 1


def test_comparison_types_follow_role_and_symptom():
    assert engine(standard()).comparisons() == [
        ("ok", "card", "detection", True),
        ("ok", "down", "detection", True),
        ("card", "down", "discrimination", True),
    ]
    other = corpus(
        capture("card", "c", [trace_card("1")], symptom="card_error"),
        capture("down", "d", [trace_down("2")], symptom="provider_error"),
    )
    assert engine(other).comparisons() == [("card", "down", "informational", False)]
    coverage = engine(standard()).evaluate(NOTHING, policy(DROP_RETRY))["coverage"]
    assert (coverage["blocking_regressions"], coverage["blocking_distinct_at_baseline"]) == (1, 3)


def test_audit_counts_collisions_the_baseline_already_had():
    built = standard()
    assert audit_exit_code(engine(built).evaluate(NOTHING, NOTHING)) == EXIT_OK
    assert audit_exit_code(engine(built).evaluate(policy(DROP_RETRY), policy(DROP_RETRY))) == EXIT_REGRESSION
    assert audit_exit_code(engine(unstable(), repeats=2).evaluate(NOTHING, NOTHING)) == EXIT_INSUFFICIENT


def random_trace(draw, trace_id: str) -> list:
    specs = [("frontend", "checkout", draw(st.sampled_from(["OK", "ERROR"])), None)]
    for _ in range(draw(st.integers(0, 4))):
        specs.append(
            (
                draw(st.sampled_from(["payment", "email"])),
                draw(st.sampled_from(["charge", "retry", "send", "call"])),
                draw(st.sampled_from(["OK", "ERROR", "UNSET"])),
                0,
            )
        )
    return spans(trace_id, *specs)


@st.composite
def corpora(draw):
    """Random small corpora with random policies, for checking the engine against a direct computation."""
    names = draw(st.lists(st.sampled_from(["ok", "card", "down", "busy"]), unique=True, min_size=2, max_size=4))
    traces = {
        name: [random_trace(draw, f"{name}-{index}") for index in range(draw(st.integers(1, 3)))]
        for name in names
    }
    rules = [
        {
            "id": f"r{index}",
            "kind": "drop_spans",
            "when": draw(
                st.sampled_from([{"name": ["retry"]}, {"service": ["email"]}, {"name": ["call"], "status": ["ERROR"]}, {}])
            ),
        }
        for index in range(draw(st.integers(0, 2)))
    ]
    return names, traces, rules, draw(st.sampled_from(names))


@settings(max_examples=150, deadline=None)
@given(corpora(), st.booleans(), st.data())
def test_verdicts_match_a_direct_set_computation(sample, swap_baseline, data):
    names, traces, rules, healthy = sample
    captures = [
        capture(
            name,
            f"c-{name}",
            traces[name],
            role="healthy" if name == healthy else "fault",
            symptom="checkout_ok" if name == healthy else "checkout_error",
            operations=len(traces[name]),
        )
        for name in names
    ]
    data.draw(st.permutations(captures))  # capture order must not matter
    engine_ = engine(corpus(*captures))
    baseline, candidate = policy(*rules), policy(*rules[: data.draw(st.integers(0, len(rules)))])
    if swap_baseline:
        baseline, candidate = candidate, baseline
    result = engine_.evaluate(baseline, candidate)

    def support(name, under):
        return {features(apply(under, trace), "K1") for trace in traces[name]}

    for entry in result["comparisons"]:
        left, right = entry["left"], entry["right"]
        base_disjoint = not support(left, baseline) & support(right, baseline)
        cand_disjoint = not support(left, candidate) & support(right, candidate)
        assert (entry["baseline_distinct"], entry["candidate_distinct"]) == (base_disjoint, cand_disjoint)
        expected = {
            (True, True): "unaffected",
            (True, False): "regression",
            (False, True): "resolved",
            (False, False): "persistent",
        }[base_disjoint, cand_disjoint]
        assert entry["verdict"] == expected
        if not cand_disjoint:
            for witness in entry["witnesses"]["shown"]:
                shared = tuple((key, count) for key, count in witness["shared_vector"])
                assert shared in support(left, candidate) and shared in support(right, candidate)
                if base_disjoint:
                    assert witness["left"]["baseline_vector"] != witness["right"]["baseline_vector"]
    blocking = [c for c in result["comparisons"] if c["blocking"]]
    regressions = sum(c["verdict"] == "regression" for c in blocking)
    assert result["coverage"]["blocking_regressions"] == regressions
    expected_exit = (
        EXIT_REGRESSION
        if regressions
        else EXIT_OK
        if any(c["baseline_distinct"] for c in blocking)
        else EXIT_INSUFFICIENT
    )
    assert check_exit_code(result) == expected_exit
    assert json.dumps(engine_.evaluate(baseline, candidate), sort_keys=True) == json.dumps(result, sort_keys=True)


def test_span_and_capture_order_do_not_change_the_result():
    shuffler = random.Random(20261219)
    names = ("a", "b", "c")
    traces = {}
    for name in names:
        built = []
        for index in range(2):
            specs = [("frontend", "checkout", shuffler.choice(["OK", "ERROR"]), None)]
            for _ in range(shuffler.randint(1, 5)):
                specs.append(
                    (
                        shuffler.choice(["payment", "email"]),
                        shuffler.choice(["charge", "retry", "send"]),
                        shuffler.choice(["OK", "ERROR", "UNSET"]),
                        None,
                    )
                )
            built.append(spans(f"{name}{index}", *specs))
        traces[name] = built
    left = corpus(*[capture(name, name, traces[name], operations=2) for name in names])
    shuffled = {name: [list(trace) for trace in traces[name]] for name in names}
    for built in shuffled.values():
        for trace in built:
            shuffler.shuffle(trace)
    right = corpus(*[capture(name, name, shuffled[name], operations=2) for name in reversed(names)])
    baseline = policy({"id": "r", "kind": "drop_spans", "when": {"name": ["retry"]}})
    assert engine(left).evaluate(baseline, NOTHING) == engine(right).evaluate(baseline, NOTHING)
