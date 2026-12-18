"""The deterministic comparison: are two failure classes still tellable apart under a view?

A failure class is *apart* from another under a view when no observation of one
carries the same evidence as any observation of the other. A *regression* is a
pair that was apart under the baseline policy and is not apart under the
candidate. Everything here is set arithmetic on a finite corpus: the same
inputs always give the same answer, and a fail always comes with a witness.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any

from .analysis import Analysis
from .corpus import Corpus
from .observe import Observation, Vector, features, make_observations
from .policy import Policy, apply, apply_counted

EXIT_OK = 0
EXIT_REGRESSION = 1
EXIT_INPUT_ERROR = 2
EXIT_INSUFFICIENT = 3

EXIT_NAMES = {
    EXIT_OK: "no_regression_on_corpus",
    EXIT_REGRESSION: "regression_found",
    EXIT_INPUT_ERROR: "input_error",
    EXIT_INSUFFICIENT: "insufficient_evidence",
}

VERDICTS = ("regression", "unaffected", "resolved", "persistent", "unevaluable")
#: How many separating keys and witnesses a report lists before it only counts.
KEY_LIMIT = 20
WITNESS_LIMIT = 6


@dataclass(frozen=True)
class ClassView:
    """One failure class under one policy: its support and a representative per vector."""

    support: frozenset[Vector]
    example: dict[Vector, tuple[str, Observation]]
    observations: int


class Engine:
    """Evaluates a corpus under policies. Each policy's view is computed once and reused."""

    def __init__(self, corpus: Corpus, analysis: Analysis):
        self.corpus = corpus
        self.analysis = analysis
        self.observations: dict[str, tuple[Observation, ...]] = {
            capture.capture_id: tuple(
                sorted(make_observations(capture, analysis.selection), key=lambda o: o.trace_id)
            )
            for capture in corpus.captures
        }
        self._vectors: dict[tuple[str, ...], dict[tuple[str, str], Vector]] = {}
        self._edits: dict[tuple[str, ...], int] = {}
        self._classes: dict[tuple[str, ...], dict[str, ClassView]] = {}
        self._screens: dict[tuple[str, ...], dict[str, dict[str, Any]]] = {}

    def _key(self, policy: Policy) -> tuple[str, ...]:
        return tuple(rule.canonical() for rule in policy.rules)

    def vectors(self, policy: Policy) -> dict[tuple[str, str], Vector]:
        """Evidence of every observation under ``policy``, keyed by ``(capture_id, trace_id)``."""
        key = self._key(policy)
        view = self._vectors.get(key)
        if view is None:
            view = {
                (capture_id, obs.trace_id): features(
                    apply(policy, obs.spans), self.analysis.representation
                )
                for capture_id, observations in self.observations.items()
                for obs in observations
            }
            self._vectors[key] = view
        return view

    def class_view(self, failure_class: str, policy: Policy) -> ClassView:
        key = self._key(policy)
        views = self._classes.setdefault(key, {})
        if failure_class not in views:
            vectors = self.vectors(policy)
            support: set[Vector] = set()
            example: dict[Vector, tuple[str, Observation]] = {}
            total = 0
            for scenario in self.corpus.classes[failure_class]:
                for capture in self.corpus.by_scenario[scenario]:
                    for obs in self.observations[capture.capture_id]:
                        vector = vectors[(capture.capture_id, obs.trace_id)]
                        support.add(vector)
                        example.setdefault(vector, (capture.capture_id, obs))
                        total += 1
            views[failure_class] = ClassView(frozenset(support), example, total)
        return views[failure_class]

    def edit_volume(self, policy: Policy) -> int:
        """How many values ``policy`` takes away across all observations."""
        key = self._key(policy)
        if key not in self._edits:
            self._edits[key] = sum(
                apply_counted(policy, obs.spans)[1]
                for observations in self.observations.values()
                for obs in observations
            )
        return self._edits[key]

    def screen(self, policy: Policy) -> dict[str, dict[str, Any]]:
        """The repeatability and completeness screen of every scenario under ``policy``."""
        key = self._key(policy)
        if key in self._screens:
            return self._screens[key]
        vectors = self.vectors(policy)
        out: dict[str, dict[str, Any]] = {}
        for scenario in self.corpus.scenarios:
            captures = self.corpus.by_scenario[scenario]
            signatures = []
            counts = []
            for capture in captures:
                counter = Counter(
                    vectors[(capture.capture_id, obs.trace_id)]
                    for obs in self.observations[capture.capture_id]
                )
                signatures.append(tuple(sorted(counter.items())))
                counts.append(sum(counter.values()))
            shapes = Counter(signatures)
            complete = all(capture.complete for capture in captures)
            reasons = []
            if sum(counts) == 0:
                reasons.append("no_observations")
            if len(captures) < self.analysis.required_repeats:
                reasons.append("under_repeated")
            if len(shapes) > 1:
                reasons.append("unstable")
            if not complete:
                reasons.append("incomplete")
            out[scenario] = {
                "status": "ok" if not reasons else "insufficient",
                "captures": len(captures),
                "observations_per_capture": counts,
                "distinct_evidence_multisets": len(shapes),
                "complete": complete,
                "required_repeats": self.analysis.required_repeats,
                "reasons": reasons,
            }
        self._screens[key] = out
        return out

    def blocking_outcome(self, baseline: Policy, policy: Policy) -> tuple[tuple, tuple]:
        """``(regressed pairs, unevaluable pairs)`` over the blocking comparisons.

        The cheap form used inside the repair search: no witnesses are built.
        """
        regressed: list[tuple] = []
        unevaluable: list[tuple] = []
        base_screen, screen = self.screen(baseline), self.screen(policy)
        for left, right, _kind, blocking in self.comparisons():
            if not blocking:
                continue
            if any(
                base_screen[s]["status"] != "ok" or screen[s]["status"] != "ok"
                for s in self.corpus.classes[left] + self.corpus.classes[right]
            ):
                unevaluable.append((left, right))
                continue
            left_view, right_view = self.class_view(left, policy), self.class_view(right, policy)
            if left_view.support & right_view.support and not (
                self.class_view(left, baseline).support & self.class_view(right, baseline).support
            ):
                regressed.append((left, right))
        return tuple(regressed), tuple(unevaluable)

    def comparisons(self) -> list[tuple[str, str, str, bool]]:
        """Every pair TellGap looks at: healthy×fault detection, same-symptom discrimination, rest informational."""
        out: list[tuple[str, str, str, bool]] = []
        for healthy in self.corpus.healthy_classes:
            for fault in self.corpus.fault_classes:
                out.append((healthy, fault, "detection", True))
        faults = self.corpus.fault_classes
        for index, left in enumerate(faults):
            for right in faults[index + 1 :]:
                same_symptom = self.corpus.symptoms[left] == self.corpus.symptoms[right]
                out.append((left, right, "discrimination" if same_symptom else "informational", same_symptom))
        return out

    def collision_fraction(self, failure_class: str, other: frozenset[Vector], policy: Policy) -> float | None:
        """Share of a class's observations whose evidence also occurs in the other class."""
        vectors = self.vectors(policy)
        hit = total = 0
        for scenario in self.corpus.classes[failure_class]:
            for capture in self.corpus.by_scenario[scenario]:
                for obs in self.observations[capture.capture_id]:
                    total += 1
                    if vectors[(capture.capture_id, obs.trace_id)] in other:
                        hit += 1
        return None if total == 0 else round(hit / total, 4)

    def _pair(
        self,
        left: str,
        right: str,
        kind: str,
        blocking: bool,
        baseline: Policy,
        candidate: Policy,
        screens: dict[str, dict[str, Any]],
        label: str,
        reveal_identity: bool,
    ) -> dict[str, Any]:
        entry: dict[str, Any] = {"left": left, "right": right, "type": kind, "blocking": blocking}
        unevaluable = []
        for view_name, view_screen in screens.items():
            for scenario in self.corpus.classes[left] + self.corpus.classes[right]:
                if view_screen[scenario]["status"] != "ok":
                    unevaluable.append(
                        {
                            "view": view_name,
                            "scenario": scenario,
                            "reasons": list(view_screen[scenario]["reasons"]),
                        }
                    )
        if unevaluable:
            entry.update(
                verdict="unevaluable",
                baseline_distinct=None,
                candidate_distinct=None,
                unevaluable=unevaluable,
            )
            return entry

        left_base, right_base = self.class_view(left, baseline), self.class_view(right, baseline)
        left_cand, right_cand = self.class_view(left, candidate), self.class_view(right, candidate)
        shared_base = sorted(left_base.support & right_base.support, key=_readable)
        shared_cand = sorted(left_cand.support & right_cand.support, key=_readable)
        base_distinct = not shared_base
        cand_distinct = not shared_cand
        if base_distinct and cand_distinct:
            verdict = "unaffected"
        elif base_distinct:
            verdict = "regression"
        elif cand_distinct:
            verdict = "resolved"
        else:
            verdict = "persistent"

        entry.update(
            verdict=verdict,
            baseline_distinct=base_distinct,
            candidate_distinct=cand_distinct,
            left_observations=left_cand.observations,
            right_observations=right_cand.observations,
        )
        base_vectors, cand_vectors = self.vectors(baseline), self.vectors(candidate)
        separating_base = left_base.support ^ right_base.support
        separating_cand = left_cand.support ^ right_cand.support
        lost = sorted(separating_base - separating_cand, key=_readable)
        entry["separating_vectors"] = {
            "baseline": len(separating_base),
            "candidate": len(separating_cand),
            "lost_count": len(lost),
            "lost": [[[k, c] for k, c in vector] for vector in lost[:KEY_LIMIT]],
            "kept": [[[k, c] for k, c in vector] for vector in sorted(separating_cand, key=_readable)[:KEY_LIMIT]],
        }
        if not cand_distinct:
            witnesses = []
            for number, vector in enumerate(shared_cand[:WITNESS_LIMIT], start=1):
                left_capture, left_obs = left_cand.example[vector]
                right_capture, right_obs = right_cand.example[vector]
                left_only = sorted(set(base_vectors[(left_capture, left_obs.trace_id)]) - set(
                    base_vectors[(right_capture, right_obs.trace_id)]
                ))
                right_only = sorted(set(base_vectors[(right_capture, right_obs.trace_id)]) - set(
                    base_vectors[(left_capture, left_obs.trace_id)]
                ))
                witnesses.append(
                    {
                        "id": f"W{number}",
                        "shared_vector": [[k, c] for k, c in vector],
                        "left": _side(left_obs, left_capture, base_vectors, reveal_identity),
                        "right": _side(right_obs, right_capture, base_vectors, reveal_identity),
                        "baseline_difference": {
                            "left_only": [[k, c] for k, c in left_only[:KEY_LIMIT]],
                            "right_only": [[k, c] for k, c in right_only[:KEY_LIMIT]],
                        },
                    }
                )
            entry["witnesses"] = {
                "count": len(shared_cand),
                "shown": witnesses,
            }
        if verdict == "regression":
            entry["collision_fraction"] = {
                "left": self.collision_fraction(left, right_cand.support, candidate),
                "right": self.collision_fraction(right, left_cand.support, candidate),
            }
        return entry

    def evaluate(
        self,
        baseline: Policy,
        candidate: Policy,
        candidate_label: str = "candidate",
        reveal_identity: bool = False,
    ) -> dict[str, Any]:
        """Compare every pair of failure classes under the two policies."""
        screens = {"baseline": self.screen(baseline), candidate_label: self.screen(candidate)}
        comparisons = [
            self._pair(left, right, kind, blocking, baseline, candidate, screens, candidate_label, reveal_identity)
            for left, right, kind, blocking in self.comparisons()
        ]
        return {"coverage": self.coverage(comparisons), "screen": screens, "comparisons": comparisons}

    def coverage(self, comparisons: list[dict[str, Any]]) -> dict[str, Any]:
        blocking = [c for c in comparisons if c["blocking"]]
        return {
            "scenarios": len(self.corpus.scenarios),
            "failure_classes": len(self.corpus.classes),
            "captures": len(self.corpus.captures),
            "observations": {
                scenario: sum(len(self.observations[c.capture_id]) for c in self.corpus.by_scenario[scenario])
                for scenario in self.corpus.scenarios
            },
            "comparisons": len(comparisons),
            "blocking_comparisons": len(blocking),
            "blocking_distinct_at_baseline": sum(1 for c in blocking if c["baseline_distinct"]),
            "blocking_regressions": sum(1 for c in blocking if c["verdict"] == "regression"),
            "blocking_persistent": sum(1 for c in blocking if c["verdict"] == "persistent"),
            "blocking_unevaluable": sum(1 for c in blocking if c["verdict"] == "unevaluable"),
        }


def _readable(vector: Vector) -> tuple:
    """Shortest evidence first, then lexicographically: the easiest witness to read leads."""
    return (len(vector), vector)


def _side(obs: Observation, capture_id: str, base_vectors: dict[tuple[str, str], Vector], reveal: bool) -> dict[str, Any]:
    side: dict[str, Any] = {
        "failure_class": obs.failure_class,
        "scenario": obs.scenario_id,
        "capture": capture_id,
        "baseline_vector": [[k, c] for k, c in base_vectors[(capture_id, obs.trace_id)]],
    }
    if reveal:
        side["trace_id"] = obs.trace_id
        side["slot"] = obs.slot
    return side


def check_exit_code(result: dict[str, Any]) -> int:
    """0 no regression on the corpus, 1 a witness exists, 3 the corpus cannot decide.

    A witness that exists is reported even if another comparison cannot be
    evaluated; missing evidence never hides a demonstrated collision.
    """
    blocking = [c for c in result["comparisons"] if c["blocking"]]
    if any(c["verdict"] == "regression" for c in blocking):
        return EXIT_REGRESSION
    if (
        not blocking
        or any(c["verdict"] == "unevaluable" for c in blocking)
        or not any(c["baseline_distinct"] for c in blocking)
    ):
        return EXIT_INSUFFICIENT
    return EXIT_OK


def audit_exit_code(result: dict[str, Any]) -> int:
    """Audit counts every collision, including ones the baseline already had."""
    blocking = [c for c in result["comparisons"] if c["blocking"]]
    if any(c["verdict"] in ("regression", "persistent") for c in blocking):
        return EXIT_REGRESSION
    if not blocking or any(c["verdict"] == "unevaluable" for c in blocking):
        return EXIT_INSUFFICIENT
    return EXIT_OK
