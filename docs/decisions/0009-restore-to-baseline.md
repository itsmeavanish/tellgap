# 0009. Restore-to-baseline repair with measured cost and separate verification

## Context

A failing check should say what to do. The cheapest sound suggestion is to give
back some of the candidate's rules until the regressed pairs are apart again.

## Decision

A unit is a candidate rule whose meaning is not in the baseline. A restoration
is a set of units; it is feasible when no blocking comparison regresses under
the candidate with those units removed. Cost is uniform (rules given back) or
measured as the volume the candidate took away and the restoration returns.
Costs are not additive across rules that drop the same records: each subset is
measured as the complete edit. The search enumerates subsets up to 16 units,
smallest first, and labels its answer. A suggested restoration never clears the
check; `--verify-with` runs it on a separate capture set.

## Consequences

- The author gets a concrete, checkable suggestion.
- Overlapping rules are costed correctly, where summing isolated costs would overstate.
- ADR 0013 corrects one assumption made here.
