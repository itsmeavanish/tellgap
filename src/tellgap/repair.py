"""Restoration: the cheapest candidate rules to take back so the regressed pairs separate again.

A *unit* is a candidate rule whose meaning is not in the baseline. Taking a set
X of units back gives the policy candidate−X. X is *feasible* when no blocking
comparison regresses under candidate−X.

Feasibility is **not** monotone. Giving back a rule returns spans to both
classes at once, and two traces that differ only in spans a rule drops can
become equal again when part of those spans come back. So the search enumerates
subsets itself and prunes only what it can prove:

* supersets of a feasible set, when no rule reads an attribute another rule
  rewrites (then restoring more never costs less);
* subsets already costing at least as much as the best found, under the same
  condition.
"""
from __future__ import annotations

import itertools
from typing import Any

from .compare import Engine
from .policy import Policy, Rule, restoring

MAX_UNITS = 16
MAX_EVALUATIONS = 20000
COST_MODES = ("uniform", "volume")
ALTERNATIVE_LIMIT = 10

LABELS = (
    "optimal",
    "feasible",
    "bounded_approximation",
    "no_supported_repair",
    "search_inconclusive",
)

LABEL_MEANINGS = {
    "optimal": "every subset was considered or validly ruled out; no cheaper restoration exists",
    "feasible": "a restoration was found before every subset could be considered; a cheaper one may exist",
    "bounded_approximation": "too many units to enumerate: a restoration was found by adding units cheapest first; the stated bounds hold",
    "no_supported_repair": "every subset was considered or validly ruled out and none restores the pairs; the cause is outside the units TellGap can give back",
    "search_inconclusive": "the search stopped before it could decide",
}


class BudgetExceeded(RuntimeError):
    """The evaluation budget ran out before the search could decide."""


def units(baseline: Policy, candidate: Policy) -> list[Rule]:
    """Candidate rules that are not in the baseline, by meaning, each once."""
    present = {rule.canonical() for rule in baseline.rules}
    seen: set[str] = set()
    out: list[Rule] = []
    for rule in candidate.rules:
        canonical = rule.canonical()
        if canonical not in present and canonical not in seen:
            seen.add(canonical)
            out.append(rule)
    return out


def baseline_intact(baseline: Policy, candidate: Policy) -> bool:
    """True when every baseline rule is still in the candidate, in its original relative order."""
    present = {rule.canonical() for rule in baseline.rules}
    kept = [rule.canonical() for rule in candidate.rules if rule.canonical() in present]
    return kept == [rule.canonical() for rule in baseline.rules]


def rule_json(rule: Rule) -> dict[str, Any]:
    out: dict[str, Any] = {"id": rule.id, "kind": rule.kind, "when": rule.when}
    if rule.attribute is not None:
        out["attribute"] = rule.attribute
    if rule.replacement is not None:
        out["replacement"] = rule.replacement
    return out


class Repairer:
    """Searches subsets of the candidate's units from the smallest up."""

    def __init__(
        self,
        engine: Engine,
        baseline: Policy,
        candidate: Policy,
        cost_mode: str = "uniform",
        max_units: int = MAX_UNITS,
        max_evaluations: int = MAX_EVALUATIONS,
    ):
        if cost_mode not in COST_MODES:
            raise ValueError(f"cost_mode must be one of {COST_MODES}, got {cost_mode!r}")
        self.engine = engine
        self.baseline = baseline
        self.candidate = candidate
        self.cost_mode = cost_mode
        self.max_units = max_units
        self.max_evaluations = max_evaluations
        self.units = units(baseline, candidate)
        #: Restoring more never costs less, and a superset of a feasible set is never
        #: cheaper: true only when no rule can change what a later rule matches on.
        self.cost_monotone = not any(rule.reads_attributes() for rule in candidate.rules)
        self._status: dict[frozenset[int], str] = {}
        self._cost: dict[frozenset[int], float] = {}
        self._candidate_unevaluable: set[tuple] | None = None
        self.evaluations = 0
        #: The units given back by the best restoration found, for building the restored policy.
        self.best: frozenset[int] | None = None

    # -- evaluation -------------------------------------------------------------------

    def policy(self, chosen: frozenset[int]) -> Policy:
        return restoring(self.candidate, [self.units[i] for i in sorted(chosen)])

    def cost(self, chosen: frozenset[int]) -> float:
        """``uniform``: rules given back. ``volume``: values the candidate took away that come back."""
        if chosen not in self._cost:
            if self.cost_mode == "uniform":
                self._cost[chosen] = float(len(chosen))
            else:
                self._cost[chosen] = float(
                    self.engine.edit_volume(self.candidate) - self.engine.edit_volume(self.policy(chosen))
                )
        return self._cost[chosen]

    def status(self, chosen: frozenset[int]) -> str:
        """``feasible``, ``regression`` or ``unevaluable``.

        A restoration is feasible when it leaves no blocking pair regressed and
        makes no pair that the candidate could evaluate impossible to evaluate.
        Pairs the candidate itself cannot evaluate stay unassessed; they were
        never the restoration's doing.
        """
        if chosen not in self._status:
            if self.evaluations >= self.max_evaluations:
                raise BudgetExceeded()
            self.evaluations += 1
            if self._candidate_unevaluable is None:
                self._candidate_unevaluable = set(
                    self.engine.blocking_outcome(self.baseline, self.candidate)[1]
                )
            regressed, unevaluable = self.engine.blocking_outcome(self.baseline, self.policy(chosen))
            if regressed:
                self._status[chosen] = "regression"
            elif not set(unevaluable) <= self._candidate_unevaluable:
                self._status[chosen] = "unevaluable"
            else:
                self._status[chosen] = "feasible"
        return self._status[chosen]

    # -- search -----------------------------------------------------------------------

    def run(self) -> dict[str, Any]:
        count = len(self.units)
        budget = self.max_evaluations

        def search_block(complete: bool = True) -> dict[str, Any]:
            return {
                "units": count,
                "evaluations": self.evaluations,
                "complete": complete,
                "max_units": self.max_units,
                "max_evaluations": budget,
            }

        report: dict[str, Any] = {
            "label": "search_inconclusive",
            "label_meaning": LABEL_MEANINGS["search_inconclusive"],
            "cost_mode": self.cost_mode,
            "cost_monotone": self.cost_monotone,
            "baseline_rules_intact": baseline_intact(self.baseline, self.candidate),
            "units": [
                {"index": index, **rule_json(unit), "single_cost": self.cost(frozenset([index]))}
                for index, unit in enumerate(self.units)
            ],
            "restored": [],
            "cost": None,
            "bounds": None,
            "alternatives": [],
            "restoring_all_units": None,
            "search": search_block(),
        }
        if count == 0:
            report.update(label="no_supported_repair", label_meaning=LABEL_MEANINGS["no_supported_repair"])
            return report
        try:
            report["restoring_all_units"] = self.status(frozenset(range(count)))
            if count <= self.max_units:
                found = self._enumerate()
                report["search"] = search_block()
                if found is None:
                    report.update(label="no_supported_repair", label_meaning=LABEL_MEANINGS["no_supported_repair"])
                    return report
                best, alternatives = found
                label = "optimal"
            else:
                best, alternatives = self._greedy()
                label = "bounded_approximation" if self.cost_monotone else "feasible"
                report["search"] = search_block(complete=False)
        except BudgetExceeded:
            before = self.evaluations
            found = self._after_budget()
            report["search"] = {**search_block(complete=False), "refinement_evaluations": self.evaluations - before}
            if found is None:
                return report
            best, alternatives = found
            label = "feasible"
        self.best = best
        report.update(
            label=label,
            label_meaning=LABEL_MEANINGS[label],
            restored=[rule_json(self.units[i]) for i in sorted(best)],
            cost=self.cost(best),
            alternatives=[sorted(self.units[i].id for i in alternative) for alternative in alternatives],
        )
        if label == "bounded_approximation":
            floor = min(self.cost(frozenset([i])) for i in range(count))
            report["bounds"] = {"cost_lower_bound": floor, "cost_upper_bound": self.cost(best)}
        return report

    def _after_budget(self) -> tuple[frozenset[int], list[frozenset[int]]] | None:
        """The budget ran out: tighten the cheapest feasible subset seen with a short greedy pass.

        The pass needs at most two evaluations per unit on top of the budget, so
        the reported answer is feasible and usually far from 'give everything back'.
        """
        self.max_evaluations = self.evaluations + 2 * len(self.units) + 1
        candidates = [subset for subset, state in self._status.items() if state == "feasible"]
        refined, _ = self._greedy()
        if self._status.get(refined) == "feasible":
            candidates.append(refined)
        if not candidates:
            return None
        return min(candidates, key=lambda s: (self.cost(s), sorted(s))), []

    def _enumerate(self) -> tuple[frozenset[int], list[frozenset[int]]] | None:
        """Visit subsets from the smallest up. Returns the cheapest found, its equals, or None."""
        count = len(self.units)
        best: frozenset[int] | None = None
        equals: list[frozenset[int]] = []
        minimals: list[frozenset[int]] = []
        for size in range(1, count + 1):
            found_at_size = False
            for combo in itertools.combinations(range(count), size):
                chosen = frozenset(combo)
                if self.cost_monotone and any(minimal <= chosen for minimal in minimals):
                    continue
                if best is not None and self._cannot_beat(chosen, best):
                    continue
                if self.status(chosen) != "feasible":
                    continue
                minimals = [minimal for minimal in minimals if not minimal <= chosen]
                minimals.append(chosen)
                found_at_size = True
                if best is None or self.cost(chosen) < self.cost(best):
                    best, equals = chosen, [chosen]
                elif self.cost(chosen) == self.cost(best) and len(equals) < ALTERNATIVE_LIMIT:
                    equals.append(chosen)
            if self.cost_mode == "uniform" and found_at_size:
                break  # every subset of this size costs the same; none was feasible below it
        return None if best is None else (best, equals)

    def _cannot_beat(self, chosen: frozenset[int], best: frozenset[int]) -> bool:
        """Sound only when restoring more never costs less (see ``cost_monotone``)."""
        if not self.cost_monotone or chosen == best:
            return False
        return max(self.cost(frozenset([i])) for i in chosen) > self.cost(best)

    def _greedy(self) -> tuple[frozenset[int], list[frozenset[int]]]:
        """Too many units to enumerate: add units cheapest first, then take back what is not needed."""
        order = sorted(
            range(len(self.units)), key=lambda i: (self.cost(frozenset([i])), self.units[i].canonical())
        )
        chosen: set[int] = set()
        for index in order:
            chosen.add(index)
            if self.status(frozenset(chosen)) == "feasible":
                break
        for index in reversed(order):
            trial = frozenset(chosen - {index})
            if trial and self.status(trial) == "feasible":
                chosen = set(trial)
        return frozenset(chosen), []
