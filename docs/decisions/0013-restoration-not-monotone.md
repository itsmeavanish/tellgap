# 0013. A restoration's feasibility is not monotone

## Status

Accepted. Corrects an assumption in the design of ADR 0009.

## Context

The repair search was designed on the claim that giving back evidence refines
what can be told apart, so a superset of a feasible restoration is feasible and
feasible sets are upward-closed. That is false for count-based evidence.

A counterexample with `K1` evidence. Two classes, each one trace; every span is
`payment/retry` with status `UNSET`, so all of them share one evidence key.

| Trace | Spans, by attribute `attempt` |
| --- | --- |
| left | `1`, `3`, `0` |
| right | `2`, `0` |

The candidate has three rules, each dropping retries of one attempt number:
`u1` drops `1`, `u2` drops `2`, `u3` drops `3`. Evidence counts left and right:

| Units given back | Left | Right | Apart? |
| --- | --- | --- | --- |
| none | 1 | 1 | no, the regression |
| `u1` | 2 | 1 | yes |
| `u1`, `u2` | 2 | 2 | **no** |
| `u1`, `u2`, `u3` | 3 | 2 | yes, the baseline |

`{u1}` is feasible and `{u1, u2}` is not. Giving back a rule returns spans to
both classes at once, and equal counts can appear where a difference was.

## Decision

The search does not rely on upward-closure. It enumerates subsets itself,
smallest first, and prunes only what it can prove:

- supersets of a feasible set, when no rule reads an attribute another rule rewrites, because then restoring more never costs less;
- subsets whose largest single-unit cost already exceeds the best found, under the same condition.

The counterexample is a test, `tests/test_repair.py::test_feasibility_is_not_monotone_so_the_search_does_not_assume_it`.

## Consequences

- Two rules that only work together are found, where a monotone search would have ruled the pair out before visiting it.
- Giving back every unit is not a guaranteed repair, so it is reported as a fact and never used as a shortcut.
- The exact search is bounded at 16 units; beyond that the answer is labelled `bounded_approximation` or `feasible`.
