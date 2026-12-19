"""Reports: the same result as JSON (for machines), Markdown (for pull requests) and text (for terminals)."""
from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable

from . import __version__
from .compare import EXIT_NAMES, VERDICTS
from .documents import dump_json
from .policy import Policy
from .repair import baseline_intact, rule_json

MARK = {
    "regression": "COLLIDES",
    "unaffected": "apart",
    "resolved": "apart",
    "persistent": "COLLIDES",
    "unevaluable": "unknown",
}


def policy_digest(policy: Policy) -> str:
    """Digest of a policy's meaning: rule meanings in order, ids excluded."""
    payload = json.dumps([rule.canonical() for rule in policy.rules], separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def policy_change(baseline: Policy, candidate: Policy) -> dict[str, Any]:
    base = {rule.canonical() for rule in baseline.rules}
    cand = {rule.canonical() for rule in candidate.rules}
    return {
        "added": [rule_json(rule) for rule in candidate.rules if rule.canonical() not in base],
        "removed": [rule_json(rule) for rule in baseline.rules if rule.canonical() not in cand],
        "baseline_rules_intact": baseline_intact(baseline, candidate),
    }


def _redact(value: Any, aliases: dict[str, str]) -> Any:
    """Replace evidence keys with stable names. Only ``[[key, count], ...]`` lists carry keys."""
    if isinstance(value, list):
        if value and all(isinstance(item, list) and len(item) == 2 and isinstance(item[0], str) for item in value):
            return [[_alias(item[0], aliases), item[1]] for item in value]
        return [_redact(item, aliases) for item in value]
    if isinstance(value, dict):
        return {key: _redact(item, aliases) for key, item in value.items()}
    return value


def _alias(key: str, aliases: dict[str, str]) -> str:
    if key not in aliases:
        aliases[key] = f"key-{len(aliases) + 1}"
    return aliases[key]


def redact(result: dict[str, Any]) -> dict[str, Any]:
    """A copy of the result in which evidence keys are named ``key-N`` in order of first appearance."""
    redacted = _redact(result, {})
    redacted["redacted"] = True
    return redacted


def format_vector(vector: Iterable[Any]) -> str:
    parts = []
    for key, count in vector:
        parts.append(f"{key}×{count}" if count != 1 else str(key))
    return ", ".join(parts) if parts else "(no evidence)"


def _apart(distinct: bool | None) -> str:
    return "unknown" if distinct is None else "apart" if distinct else "collides"


def _scenario_line(screen: dict[str, dict[str, Any]]) -> str:
    okay = [name for name, state in screen.items() if state["status"] == "ok"]
    return f"{len(okay)}/{len(screen)} scenarios ok"


def to_json(result: dict[str, Any]) -> str:
    return dump_json(result)


def to_text(result: dict[str, Any]) -> str:
    lines: list[str] = []
    corpus, analysis = result["corpus"], result["analysis"]
    lines.append(
        f"tellgap {result['tellgap_version']} · {result['mode']} · corpus \"{corpus['id']}\" ({corpus['sensitivity']}) · "
        f"{corpus['captures']} captures · {corpus['scenarios']} scenarios · {corpus['failure_classes']} failure classes"
    )
    lines.append(
        f"analysis: scope {analysis['scope']} · selection {analysis['selection']['type']} · "
        f"representation {analysis['representation']} · repeats {analysis['required_repeats']}"
    )
    if "change" in result["policies"]:
        change = result["policies"]["change"]
        lines.append(
            f"candidate: +{len(change['added'])} rules, -{len(change['removed'])} rules, "
            f"baseline rules {'intact' if change['baseline_rules_intact'] else 'moved or removed'}"
        )
    if result.get("conformance"):
        notes = result["conformance"]["notes"]
        total = sum(note["spans_with_non_string_value"] for note in notes)
        lines.append(
            f"note: {total} span(s) carry a non-string value for an attribute a rule matches on "
            f"({', '.join(sorted({note['attribute'] for note in notes}))}); a Collector condition with a "
            "string literal would not match them. See conformance in the JSON result."
        )
    screen = result["screen"]
    views = list(screen)
    lines.append("screen: " + " · ".join(f"{view}: {_scenario_line(screen[view])}" for view in views))
    lines.append("")
    lines.append(f"{'pair':<48} {'type':<15} {'baseline':<9} {views[1]:<9} verdict")
    for entry in result["comparisons"]:
        verdict = entry["verdict"]
        if verdict == "unevaluable":
            verdict += " (" + ", ".join(sorted({r for u in entry["unevaluable"] for r in u["reasons"]})) + ")"
        blocking = "" if entry["blocking"] else "  [informational]"
        pair = f"{entry['left']} / {entry['right']}"
        lines.append(
            f"{pair:<48.48} {entry['type']:<15} "
            f"{_apart(entry['baseline_distinct']):<9} {_apart(entry['candidate_distinct']):<9} {verdict}{blocking}"
        )
    shown = [c for c in result["comparisons"] if c.get("witnesses")]
    if shown:
        lines.append("")
        lines.append("witnesses")
        for entry in shown:
            witnesses = entry["witnesses"]
            lines.append(f"  {entry['left']} / {entry['right']} ({entry['verdict']}, {witnesses['count']} shared)")
            for witness in witnesses["shown"]:
                lines.append(f"    {witness['id']} both now carry: {format_vector(witness['shared_vector'])}")
                difference = witness["baseline_difference"]
                lines.append(f"       at baseline only {entry['left']} had: {format_vector(difference['left_only'])}")
                lines.append(f"       at baseline only {entry['right']} had: {format_vector(difference['right_only'])}")
    repair = result.get("repair")
    if repair:
        lines.append("")
        lines.append(
            f"repair: {repair['label']} · give back {len(repair['restored'])} rule(s) · cost {repair['cost']} "
            f"({repair['cost_mode']}) · {repair['search']['evaluations']} subset(s) evaluated"
        )
        for rule in repair["restored"]:
            lines.append(f"  restore {rule['id']}: {rule['kind']} when {json.dumps(rule['when'], sort_keys=True)}")
        lines.append(f"  {repair['label_meaning']}")
        if not repair["baseline_rules_intact"]:
            lines.append("  note: the candidate moves or removes baseline rules; giving back added rules cannot undo that")
    verification = result.get("verification")
    if verification:
        lines.append(f"verification on \"{verification['corpus']}\": {verification['summary']}")
    lines.append("")
    lines.append(f"exit {result['exit_code']} · {result['exit_name']}")
    return "\n".join(lines) + "\n"


def to_markdown(result: dict[str, Any]) -> str:
    corpus, analysis = result["corpus"], result["analysis"]
    views = list(result["screen"])
    title = {
        "regression_found": "Regression found",
        "no_regression_on_corpus": "No regression on the evaluated corpus",
        "insufficient_evidence": "Insufficient evidence",
        "input_error": "Input error",
    }.get(result["exit_name"], result["exit_name"])
    lines = [f"## TellGap: {title}", ""]
    lines.append(
        f"`tellgap` {result['tellgap_version']} · corpus `{corpus['id']}` ({corpus['sensitivity']}) · "
        f"{corpus['captures']} captures · {corpus['scenarios']} scenarios · {corpus['failure_classes']} failure classes"
    )
    lines.append("")
    lines.append(
        f"Scope `{analysis['scope']}` · selection `{analysis['selection']['type']}` · "
        f"representation `{analysis['representation']}` · repeats {analysis['required_repeats']}. "
        "A pass means no collision on the evaluated corpus. A fail is a reproducible witness."
    )
    lines.append("")
    lines.append("| Comparison | Type | Baseline | " + " | ".join(_capitalise(view) for view in views[1:]) + " | Verdict |")
    lines.append("|---|---|---|---|---|")
    for entry in result["comparisons"]:
        verdict = entry["verdict"]
        if verdict == "unevaluable":
            reasons = ", ".join(sorted({r for u in entry["unevaluable"] for r in u["reasons"]}))
            verdict = f"unevaluable ({reasons})"
        if not entry["blocking"]:
            verdict += " · informational"
        if verdict == "regression":
            verdict = f"**{verdict}**"
        lines.append(
            f"| `{entry['left']}` vs `{entry['right']}` | {entry['type']} | {_apart(entry['baseline_distinct'])} | "
            + " | ".join(_apart(entry["candidate_distinct"]) for _ in views[1:])
            + f" | {verdict} |"
        )
    lines.append("")
    lines.append("Screen: " + "; ".join(f"**{view}** {_scenario_line(result['screen'][view])}" for view in views) + ".")
    if result.get("conformance"):
        lines.append("")
        lines.append(f"**Conformance note.** {result['conformance']['statement']}")
        for note in result["conformance"]["notes"]:
            lines.append(
                f"- `{note['rule']}` in the {note['policy']} policy matches on `{note['attribute']}`, "
                f"which {note['spans_with_non_string_value']} span(s) carry as a non-string value"
            )
    lines.append("")
    shown = [c for c in result["comparisons"] if c.get("witnesses")]
    if shown:
        lines.append("### Witnesses")
        lines.append("")
        for entry in shown:
            witnesses = entry["witnesses"]
            lines.append(
                f"**`{entry['left']}` vs `{entry['right']}`** ({entry['verdict']}; "
                f"{witnesses['count']} shared evidence vector{'s' if witnesses['count'] != 1 else ''})"
            )
            lines.append("")
            for witness in witnesses["shown"]:
                collision = entry.get("collision_fraction")
                lines.append(f"- **{witness['id']}** both now carry: `{format_vector(witness['shared_vector'])}`")
                lines.append(
                    f"  - at baseline only `{entry['left']}` had: `{format_vector(witness['baseline_difference']['left_only'])}`"
                )
                lines.append(
                    f"  - at baseline only `{entry['right']}` had: `{format_vector(witness['baseline_difference']['right_only'])}`"
                )
            if shown and entry.get("collision_fraction"):
                fraction = entry["collision_fraction"]
                lines.append("")
                lines.append(
                    f"Under the candidate, {_share(fraction['left'], entry['left_observations'])} of "
                    f"`{entry['left']}` and {_share(fraction['right'], entry['right_observations'])} of "
                    f"`{entry['right']}` are indistinguishable from the other class."
                )
            lines.append("")
    repair = result.get("repair")
    if repair:
        lines.append("### Suggested restoration")
        lines.append("")
        lines.append(
            f"**{repair['label']}** · give back {len(repair['restored'])} rule(s) · cost {repair['cost']} "
            f"({repair['cost_mode']}) · {repair['search']['evaluations']} subset(s) evaluated."
        )
        lines.append("")
        for rule in repair["restored"]:
            lines.append(f"- `{rule['id']}`: `{rule['kind']}` when `{json.dumps(rule['when'], sort_keys=True)}`")
        lines.append("")
        lines.append(repair["label_meaning"].capitalize() + ".")
        if not repair["baseline_rules_intact"]:
            lines.append("")
            lines.append(
                "The candidate moves or removes baseline rules; giving back the added rules cannot undo that."
            )
        lines.append("")
        lines.append("A suggested restoration never clears this check on its own: apply it and run the check again.")
        lines.append("")
    verification = result.get("verification")
    if verification:
        lines.append(f"Verified on a separate capture set (`{verification['corpus']}`): {verification['summary']}.")
        lines.append("")
    lines.append(f"Exit code {result['exit_code']} (`{result['exit_name']}`).")
    lines.append("")
    return "\n".join(lines)


def _capitalise(label: str) -> str:
    return label[:1].upper() + label[1:]


def _share(fraction: float | None, total: int) -> str:
    """'all 100 observations', 'none of the 100 observations', or '67 of the 100 observations (67%)'."""
    if fraction is None:
        return "an unknown share of the observations" if total else "no observations"
    count = round(fraction * total)
    if count == total:
        return f"all {total} observations"
    if count == 0:
        return f"none of the {total} observations"
    return f"{count} of the {total} observations ({fraction:.0%})"


__all__ = [
    "EXIT_NAMES",
    "MARK",
    "VERDICTS",
    "format_vector",
    "policy_change",
    "policy_digest",
    "redact",
    "to_json",
    "to_markdown",
    "to_text",
]
