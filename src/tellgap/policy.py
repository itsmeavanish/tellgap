"""Policies: ordered rules applied to raw records before any evidence is extracted.

A policy is TellGap's own small, versioned representation. V1 has three kinds,
all deterministic and record-local: ``drop_spans`` removes matching spans,
``drop_attribute`` removes an attribute, ``mask_attribute`` replaces one value
with a fixed token. Sampling and transforms that add or rewrite are out of scope.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Iterable, Iterator, Mapping

from .model import Span

KINDS = ("drop_spans", "drop_attribute", "mask_attribute")
MATCH_FIELDS = ("service", "name", "kind", "status")
SCHEMA_VERSION = "1.0"


class PolicyError(ValueError):
    """The policy document is malformed or uses something outside V1."""


def _choices(value: Any, where: str) -> list[str]:
    if isinstance(value, (list, tuple)):
        return sorted(str(item) for item in value)
    return [str(value)]


def _normalise_when(when: Any, where: str) -> dict[str, Any]:
    if when is None:
        return {}
    if not isinstance(when, Mapping):
        raise PolicyError(f"{where}: 'when' must be an object")
    unknown = set(when) - set(MATCH_FIELDS) - {"attributes"}
    if unknown:
        raise PolicyError(f"{where}: unknown 'when' field {sorted(unknown)[0]!r}")
    out: dict[str, Any] = {}
    for field in MATCH_FIELDS:
        if field in when:
            out[field] = _choices(when[field], f"{where}.when.{field}")
    if "attributes" in when:
        attributes = when["attributes"]
        if not isinstance(attributes, Mapping):
            raise PolicyError(f"{where}.when.attributes: must be an object")
        out["attributes"] = {str(k): str(v) for k, v in sorted(attributes.items())}
    return out


@dataclass(frozen=True)
class Rule:
    id: str
    kind: str
    when: Mapping[str, Any]
    attribute: str | None = None
    replacement: str | None = None

    def canonical(self) -> str:
        """Identity of a rule's meaning, independent of its id."""
        return json.dumps(
            {"kind": self.kind, "when": self.when, "attribute": self.attribute, "replacement": self.replacement},
            sort_keys=True,
            separators=(",", ":"),
        )

    def touches_attributes(self) -> bool:
        return self.kind in ("drop_attribute", "mask_attribute")

    def reads_attributes(self) -> bool:
        return bool(self.when.get("attributes"))


@dataclass(frozen=True)
class Policy:
    rules: tuple[Rule, ...]

    def by_id(self) -> dict[str, Rule]:
        return {rule.id: rule for rule in self.rules}


def load_rule(obj: Any, where: str) -> Rule:
    if not isinstance(obj, Mapping):
        raise PolicyError(f"{where}: rule must be an object")
    rule_id, kind = obj.get("id"), obj.get("kind")
    if not isinstance(rule_id, str) or not rule_id:
        raise PolicyError(f"{where}: rule needs a non-empty string 'id'")
    if kind not in KINDS:
        raise PolicyError(f"{where}: kind must be one of {KINDS}, got {kind!r}")
    when = _normalise_when(obj.get("when"), where)
    attribute, replacement = obj.get("attribute"), obj.get("replacement")
    if kind == "drop_spans":
        if attribute is not None or replacement is not None:
            raise PolicyError(f"{where}: drop_spans takes no 'attribute' or 'replacement'")
        return Rule(rule_id, kind, when)
    if not isinstance(attribute, str) or not attribute:
        raise PolicyError(f"{where}: {kind} needs a string 'attribute'")
    if kind == "mask_attribute":
        if not isinstance(replacement, str):
            raise PolicyError(f"{where}: mask_attribute needs a string 'replacement'")
    elif replacement is not None:
        raise PolicyError(f"{where}: drop_attribute takes no 'replacement'")
    return Rule(rule_id, kind, when, attribute, replacement)


def load_policy(obj: Any) -> Policy:
    """Validate a policy document. Unknown fields and kinds are errors, never guesses."""
    if not isinstance(obj, Mapping):
        raise PolicyError("policy: expected an object")
    version = obj.get("schema_version", SCHEMA_VERSION)
    if version != SCHEMA_VERSION:
        raise PolicyError(f"policy: unsupported schema_version {version!r}")
    unknown = set(obj) - {"schema_version", "rules"}
    if unknown:
        raise PolicyError(f"policy: unknown field {sorted(unknown)[0]!r}")
    raw_rules = obj.get("rules", [])
    if not isinstance(raw_rules, list):
        raise PolicyError("policy: 'rules' must be a list")
    rules = tuple(load_rule(item, f"policy.rules[{index}]") for index, item in enumerate(raw_rules))
    ids = [rule.id for rule in rules]
    if len(set(ids)) != len(ids):
        raise PolicyError("policy: rule ids must be unique")
    return Policy(rules)


def matches(span: Span, when: Mapping[str, Any]) -> bool:
    for field in MATCH_FIELDS:
        if field in when and getattr(span, field) not in when[field]:
            return False
    for key, expected in when.get("attributes", {}).items():
        if span.attribute(key) != expected:
            return False
    return True


def _plain_drops(policy: Policy) -> bool:
    """True when every rule only drops spans and no rule reads an attribute.

    Then no rule changes what a later rule matches on, and one pass over the
    spans with all rules at once gives the same result as applying them in order.
    """
    return all(rule.kind == "drop_spans" and not rule.reads_attributes() for rule in policy.rules)


def apply(policy: Policy, spans: Iterable[Span]) -> list[Span]:
    """Apply the rules in order. Each output span is a function of its input span alone."""
    if _plain_drops(policy):
        rules = policy.rules
        return [span for span in spans if not any(matches(span, rule.when) for rule in rules)]
    out = list(spans)
    for rule in policy.rules:
        kept: list[Span] = []
        for span in out:
            if not matches(span, rule.when):
                kept.append(span)
                continue
            if rule.kind == "drop_spans":
                continue
            attributes = [(k, v) for k, v in span.attributes if k != rule.attribute]
            if rule.kind == "mask_attribute":
                attributes.append((rule.attribute, rule.replacement))
            if rule.kind == "mask_attribute":
                # The replacement is a string, so the attribute is no longer a typed value.
                kept.append(span.replace_attributes(attributes, [key for key in span.typed if key != rule.attribute]))
            else:
                kept.append(span.replace_attributes(attributes))
        out = kept
    return out


def apply_counted(policy: Policy, spans: Iterable[Span]) -> tuple[list[Span], int]:
    """Like :func:`apply`, also returning how many values the policy took away.

    One per span dropped, one per attribute removed, one per attribute value
    replaced. A rule that matches but changes nothing counts zero.
    """
    if _plain_drops(policy):
        material = list(spans)
        out = apply(policy, material)
        return out, len(material) - len(out)
    out = list(spans)
    edits = 0
    for rule in policy.rules:
        kept: list[Span] = []
        for span in out:
            if not matches(span, rule.when):
                kept.append(span)
                continue
            if rule.kind == "drop_spans":
                edits += 1
                continue
            attributes = [(k, v) for k, v in span.attributes if k != rule.attribute]
            if rule.kind == "mask_attribute":
                attributes.append((rule.attribute, rule.replacement))
            if sorted(attributes) != list(span.attributes):
                edits += 1
            if rule.kind == "mask_attribute":
                # The replacement is a string, so the attribute is no longer a typed value.
                kept.append(span.replace_attributes(attributes, [key for key in span.typed if key != rule.attribute]))
            else:
                kept.append(span.replace_attributes(attributes))
        out = kept
    return out, edits


def restoring(policy: Policy, restored: Iterable[Rule]) -> Policy:
    """The same policy with the given rules removed, i.e. with their effect given back."""
    gone = {rule.canonical() for rule in restored}
    return Policy(tuple(rule for rule in policy.rules if rule.canonical() not in gone))


def drops_everything(policy: Policy) -> bool:
    return any(rule.kind == "drop_spans" and not rule.when for rule in policy.rules)


def interactions(policy: Policy) -> bool:
    """True when an attribute rule could change what a later rule matches on.

    In that case the fast, order-independent evaluation of candidate views is not
    allowed and every view must be computed by applying the rules in order.
    """
    for index, rule in enumerate(policy.rules):
        if not rule.touches_attributes():
            continue
        for later in policy.rules[index + 1 :]:
            if later.reads_attributes() and rule.attribute in later.when["attributes"]:
                return True
    return False


def describe(rule: Rule) -> str:
    return f"{rule.kind} ({rule.id})"


def rules_of(policy: Policy) -> Iterator[Rule]:
    return iter(policy.rules)
