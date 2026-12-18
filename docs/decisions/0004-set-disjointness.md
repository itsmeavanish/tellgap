# 0004. Set disjointness is the comparison contract

## Context

Recorded executions could be matched one to one by a slot or operation id and
compared. Real systems repeat operations with different counts, so a matching
would either fail often or need tolerances that weaken the claim.

## Decision

Two failure classes are apart under a policy when the set of evidence vectors of
one is disjoint from the set of the other. A regression is a pair that was apart
under the baseline and is not under the candidate. Slot ids are used only for
the repeatability screen and display.

## Consequences

- The claim is exact and needs no threshold.
- One shared evidence vector is a collision. That is strict by design: it is a recorded instance of two causes that look the same.
- Repeatability must be screened separately; `docs/design.md` section 10 and the `screen` in every result do that.
