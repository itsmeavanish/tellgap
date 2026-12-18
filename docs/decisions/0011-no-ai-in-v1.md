# 0011. No AI in the V1 decision path

## Context

A language model could summarise a witness or guess a repair. It could also
make the verdict unreproducible.

## Decision

No AI in the V1 decision path. Every verdict is set arithmetic on recorded
spans and gives the same answer on every run.

## Consequences

- A fail can be reproduced by hand from the two named traces.
- A pass cannot be explained away as a model's opinion.
- Presentation help remains possible later, outside the decision.
