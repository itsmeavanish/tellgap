"""Restoration: units, costs, the subset search and its labels."""
from __future__ import annotations

from pathlib import Path

import pytest

from tellgap.analysis import Analysis, load_analysis
from tellgap.cli import verify
from tellgap.compare import Engine
from tellgap.corpus import load_corpus
from tellgap.documents import load_document
from tellgap.fixtures.toy_checkout import POLICIES, write_corpus
from tellgap.observe import Selection
from tellgap.policy import Policy, load_policy
from tellgap.repair import Repairer, baseline_intact, units

from conftest import DROP_EMAIL, DROP_RETRY, capture, corpus, engine, pair, policy, spans, standard, trace_card, trace_down, trace_ok

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DEFAULT = Analysis("trace", Selection("workflow", (), (), None), "K1", 1)


def example_policy(name: str) -> Policy:
    return load_policy(POLICIES[name])


def ids(outcome: dict) -> list[str]:
    return sorted(rule["id"] for rule in outcome["restored"])


def toy(root: Path) -> Engine:
    """The toy checkout corpus written to disk and loaded like any other corpus."""
    write_corpus(root)
    analysis = load_analysis(load_document(root / "analysis.json"))
    return Engine(load_corpus(root), analysis)


def test_the_cheapest_restoration_gives_back_one_rule():
    candidate = policy(DROP_RETRY, DROP_EMAIL)
    outcome = Repairer(engine(standard()), policy(), candidate, "uniform").run()
    assert (outcome["label"], ids(outcome), outcome["cost"]) == ("optimal", ["drop-retry"], 1.0)
    assert outcome["search"]["complete"] is True
    assert outcome["baseline_rules_intact"] is True


def test_units_are_candidate_rules_absent_from_the_baseline_by_meaning():
    baseline = policy(DROP_RETRY)
    candidate = policy(DROP_RETRY, DROP_EMAIL, dict(DROP_EMAIL, id="twin"))
    assert [unit.id for unit in units(baseline, candidate)] == ["drop-email"]
    assert [unit.id for unit in units(policy(), baseline)] == ["drop-retry"]


def test_rules_the_baseline_already_has_are_never_proposed(tmp_path):
    search = Repairer(toy(tmp_path), example_policy("baseline.json"), example_policy("drop-provider-call.json"))
    assert [unit.id for unit in search.units] == ["drop-provider-call"]
    assert ids(search.run()) == ["drop-provider-call"]


def test_complementary_units_are_only_feasible_together(tmp_path):
    search = Repairer(
        toy(tmp_path), example_policy("baseline.json"), example_policy("drop-provider-and-retries.json")
    )
    assert search.status(frozenset([0])) == "regression"
    assert search.status(frozenset([1])) == "regression"
    outcome = search.run()
    assert (outcome["label"], ids(outcome)) == ("optimal", ["drop-provider-call", "drop-retries"])
    assert outcome["alternatives"] == [["drop-provider-call", "drop-retries"]]


def test_costs_do_not_add_across_overlapping_rules(tmp_path):
    search = Repairer(
        toy(tmp_path), example_policy("baseline.json"), example_policy("overlapping-drops.json"), "volume"
    )
    alone = [search.cost(frozenset([index])) for index in range(2)]
    together = search.cost(frozenset([0, 1]))
    assert alone == [0.0, 0.0]  # either rule alone still drops what the other drops
    assert together == 15.0 > sum(alone)
    outcome = search.run()
    assert (outcome["label"], ids(outcome), outcome["cost"]) == (
        "optimal",
        ["drop-payment-clients", "drop-provider-call"],
        together,
    )


def test_volume_cost_prefers_the_rule_that_returns_less():
    circuit = spans(
        "3",
        ("frontend", "checkout", "ERROR", None),
        ("payment", "charge", "ERROR", 0),
        ("email", "send", "UNSET", 0),
        ("payment", "retry", "UNSET", 1),
        ("payment", "circuit", "UNSET", 1),
        ("payment", "circuit", "UNSET", 1),
        ("payment", "circuit", "UNSET", 1),
    )
    built = corpus(
        capture("ok", "o", [trace_ok("1")], role="healthy", symptom="checkout_ok"),
        capture("card", "c", [trace_card("2")]),
        capture("down", "d", [circuit]),
    )
    candidate = policy(DROP_RETRY, {"id": "drop-circuit", "kind": "drop_spans", "when": {"name": ["circuit"]}})
    volume = Repairer(engine(built), policy(), candidate, "volume").run()
    assert (volume["label"], ids(volume), volume["cost"]) == ("optimal", ["drop-retry"], 1.0)
    uniform = Repairer(engine(built), policy(), candidate, "uniform").run()
    assert (uniform["label"], uniform["cost"]) == ("optimal", 1.0)
    assert sorted(uniform["alternatives"]) == [["drop-circuit"], ["drop-retry"]]


DROP_MASKED = {"id": "drop-masked", "kind": "drop_spans", "when": {"attributes": {"token": "***"}}}
MASK = {
    "id": "mask",
    "kind": "mask_attribute",
    "when": {"name": ["call"]},
    "attribute": "token",
    "replacement": "***",
}


def reordered_interacting() -> tuple:
    """Baseline masks then drops nothing; the candidate runs the same two rules in the other order."""
    with_call = spans("1", ("frontend", "checkout", "ERROR", None), ("payment", "call", "OK", 0, {"token": "abc"}))
    plain = spans("2", ("frontend", "checkout", "ERROR", None))
    return (
        corpus(capture("p", "p", [with_call]), capture("q", "q", [plain])),
        policy(DROP_MASKED, MASK),
        policy(MASK, DROP_MASKED),
    )


def test_no_supported_repair_when_the_candidate_reorders_baseline_rules():
    built, baseline, candidate = reordered_interacting()
    assert pair(engine(built).evaluate(baseline, candidate), "p", "q")["verdict"] == "regression"
    assert baseline_intact(baseline, candidate) is False
    outcome = Repairer(engine(built), baseline, candidate).run()
    assert (outcome["label"], outcome["units"], outcome["restored"]) == ("no_supported_repair", [], [])


def test_when_the_budget_runs_out_the_answer_is_feasible_but_not_proven_cheapest():
    candidate = policy(DROP_RETRY, DROP_EMAIL)
    one = Repairer(engine(standard()), policy(), candidate, max_evaluations=1).run()
    # The one subset evaluated within the budget, everything, is feasible; a short greedy
    # pass then tightens it. Nothing cheaper than the answer was ruled out, so not 'optimal'.
    assert (one["label"], one["search"]["complete"], ids(one)) == ("feasible", False, ["drop-retry"])
    assert one["search"]["evaluations"] > one["search"]["max_evaluations"]
    nothing = Repairer(engine(standard()), policy(), candidate, max_evaluations=0).run()
    assert (nothing["label"], ids(nothing)) == ("feasible", ["drop-retry"])


def test_a_budget_of_zero_cannot_prove_that_nothing_works():
    built, baseline, _ = reordered_interacting()
    extra = {"id": "extra", "kind": "drop_spans", "when": {"name": ["nothing-matches"]}}
    # The candidate dropped the baseline's first rule; giving back its own rule cannot repair that.
    candidate = policy(MASK, DROP_MASKED, extra)
    assert pair(engine(built).evaluate(baseline, candidate), "p", "q")["verdict"] == "regression"
    assert Repairer(engine(built), baseline, candidate).run()["label"] == "no_supported_repair"
    assert Repairer(engine(built), baseline, candidate, max_evaluations=0).run()["label"] == "search_inconclusive"


def test_too_many_units_to_enumerate_gives_a_bounded_approximation(tmp_path):
    rules = POLICIES["drop-provider-and-retries.json"]["rules"] + [
        rule for rule in POLICIES["drop-email.json"]["rules"] if rule["id"] == "drop-email"
    ]
    outcome = Repairer(toy(tmp_path), example_policy("baseline.json"), load_policy({"rules": rules}), "uniform", max_units=2).run()
    assert outcome["label"] == "bounded_approximation"
    assert ids(outcome) == ["drop-provider-call", "drop-retries"]
    assert outcome["bounds"] == {"cost_lower_bound": 1.0, "cost_upper_bound": 2.0}


def non_monotone() -> tuple:
    """Restoring one unit separates the classes; restoring that unit and another collides them again."""
    left = spans(
        "1",
        ("frontend", "checkout", "ERROR", None),
        ("payment", "retry", "UNSET", None, {"attempt": "1"}),
        ("payment", "retry", "UNSET", None, {"attempt": "3"}),
        ("payment", "retry", "UNSET", None, {"attempt": "0"}),
    )
    right = spans(
        "2",
        ("frontend", "checkout", "ERROR", None),
        ("payment", "retry", "UNSET", None, {"attempt": "2"}),
        ("payment", "retry", "UNSET", None, {"attempt": "0"}),
    )
    # Each unit drops retries of one attempt number: u1 and u3 only on the left, u2 only on the right.
    candidate = policy(
        *(
            {"id": f"u{number}", "kind": "drop_spans", "when": {"name": ["retry"], "attributes": {"attempt": str(number)}}}
            for number in (1, 2, 3)
        )
    )
    return corpus(capture("left", "l", [left]), capture("right", "r", [right])), candidate


def test_feasibility_is_not_monotone_so_the_search_does_not_assume_it():
    built, candidate = non_monotone()
    search = Repairer(engine(built), policy(), candidate, "uniform")
    assert search.status(frozenset()) == "regression"
    assert search.status(frozenset([0])) == "feasible"
    assert search.status(frozenset([1])) == "feasible"
    assert search.status(frozenset([0, 1])) == "regression"  # a superset of two feasible sets
    assert search.status(frozenset([0, 1, 2])) == "feasible"
    outcome = search.run()
    assert (outcome["label"], ids(outcome)) == ("optimal", ["u1"])
    volume = Repairer(engine(built), policy(), candidate, "volume").run()
    assert (volume["label"], ids(volume)) == ("optimal", ["u1"])


def test_pairs_the_candidate_could_not_evaluate_are_not_blamed_on_the_restoration():
    built = load_corpus(EXAMPLES / "corpus-incomplete")
    analysis = load_analysis(load_document(EXAMPLES / "corpus-incomplete" / "analysis.json"))
    outcome = Repairer(Engine(built, analysis), example_policy("baseline.json"), example_policy("drop-provider-call.json")).run()
    assert (outcome["label"], ids(outcome)) == ("optimal", ["drop-provider-call"])


def test_verification_on_a_separate_corpus_can_refute_the_restoration():
    busy = spans(
        "4",
        ("frontend", "checkout", "ERROR", None),
        ("payment", "charge", "ERROR", 0),
        ("email", "send", "UNSET", 0),
        ("payment", "retry", "UNSET", 1),
        ("payment", "call", "ERROR", 1),
    )
    separate = corpus(
        capture("ok", "o", [trace_ok("1")], role="healthy", symptom="checkout_ok"),
        capture("card", "c", [trace_card("2")]),
        capture("down", "d", [trace_down("3")]),
        capture("busy", "b", [busy]),
    )
    candidate = policy(DROP_RETRY, {"id": "drop-call", "kind": "drop_spans", "when": {"name": ["call"]}})
    main = Repairer(engine(standard()), policy(), candidate)
    outcome = main.run()
    assert ids(outcome) == ["drop-retry"]  # on the main corpus only the retries matter
    restored = main.policy(main.best)
    report = verify(separate, DEFAULT, policy(), candidate, restored)
    assert (report["candidate_exit_code"], report["restored_exit_code"]) == (1, 1)
    assert report["summary"] == "a regression remains under the restored policy"
    confirmed = verify(standard(), DEFAULT, policy(), candidate, restored)
    assert confirmed["summary"] == "the restored policy separates every blocking pair the candidate broke"
    no_regression = verify(standard(), DEFAULT, policy(), policy(DROP_EMAIL), policy(DROP_EMAIL))
    assert no_regression["summary"].startswith("the candidate does not regress")


def test_invalid_cost_mode_is_rejected():
    with pytest.raises(ValueError, match="cost_mode"):
        Repairer(engine(standard()), policy(), policy(), "lines-of-config")
