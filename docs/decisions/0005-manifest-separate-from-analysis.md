# 0005. The capture manifest is separate from the analysis configuration

## Context

The same recorded failures can be analysed under different scopes, selections
and representations. If capture files carried those choices, every new question
would need the corpus rewritten.

## Decision

The manifest records facts only: identity, workflow, provenance digests, ground
truth with its oracle, the capture window and digest, quality counts and a
sensitivity class. The analysis configuration records interpretation: scope,
selection, representation, required repeats. Neither reads the other's job.

## Consequences

- One corpus serves several analyses.
- A label or an identity field can never leak into evidence, because the manifest is not where evidence keys come from.
- Unknown manifest fields are errors, so a fact cannot be silently ignored.
