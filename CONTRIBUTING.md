# Contributing

TellGap is a test, and its own bar is that of a test: the same inputs must give
the same answer, and a failure must point at something a person can open.

## Setup

```bash
python -m pip install -e .[dev]
python -m pytest
```

Python 3.12 or later. The package has no runtime dependencies; keep it that way
unless a change cannot be made without one.

## Before you open a pull request

- `python -m pytest` passes, including the property tests.
- `python scripts/regenerate_examples.py --check` passes if you touched the
  example generator.
- `python scripts/check_workflows.py` passes if you touched `action/` or a workflow.
- Documentation that describes behaviour you changed is updated in the same change.

## Conventions

**Determinism is the product.** Repeated runs are byte-identical: sorted
containers, stable ordering, no time stamps, randomness or environment in a
result. If a change needs order, sort explicitly.

**Facts and choices stay apart.** A capture manifest records what happened; the
analysis configuration records how to read it. Labels, identity fields and
timing never become evidence.

**Policies are record-local and ordered.** An output span is a function of its
input span alone. A rule that needs to see other spans is out of scope for V1.

**A verdict is set arithmetic.** No model, no threshold, no AI in the decision
path (ADR 0011). If you believe a heuristic belongs there, open an issue first.

**Prove it or do not prune by it.** The repair search once assumed that
restoring more evidence never harms; that was false (ADR 0013). Any pruning rule
in the search states the condition under which it is sound and has a test that
fails without it.

**Every outcome is honest about what it does not know.** Exit 3 exists so that
missing evidence is never reported as a pass, and so that it never hides a
demonstrated collision.

**Record decisions.** A change to what TellGap claims, compares or suggests gets
a decision record in `docs/decisions/` stating its context and consequences.
A correction to an earlier record is a new record that names it, not an edit.

**Tests state scenarios in a few lines.** `tests/conftest.py` builds corpora
in memory; `tellgap.fixtures.toy_checkout` builds the committed example.
Property tests compare the engine with a direct computation.

**No invented deadlines.** Work is described by the evidence that finishes it.

## Committing

- Commits say what became true.
- The default branch is protected by the project's own check: a pull request that
  changes `examples/policies/collector.json` is judged by TellGap.
