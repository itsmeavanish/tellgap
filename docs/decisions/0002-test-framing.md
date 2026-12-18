# 0002. A fail is a witness; a pass covers only the corpus

## Context

The gate needed an outcome model a pull-request author can act on and cannot
over-read.

## Decision

TellGap behaves like a test. Exit 0 means no regression on the evaluated corpus
and nothing more. Exit 1 means a regression exists and the report names two
recorded traces that have become indistinguishable, what each looked like before,
and how much of each class now collides. Exit 3 says the corpus cannot decide.

## Consequences

- A green check is never a claim about traffic that was not recorded.
- Every reported regression can be reproduced by opening the two traces.
- A corpus that covers little produces exit 3, not a reassuring green.
