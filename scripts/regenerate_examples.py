"""Write the committed examples from the generator, or check that they are up to date.

    python scripts/regenerate_examples.py           # rewrite examples/ from the generator
    python scripts/regenerate_examples.py --check   # fail if examples/ differs from the generator

The committed examples are the generator's output, byte for byte, so a reader can
trust that `tellgap demo` and `examples/` show the same thing.
"""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tellgap.fixtures.toy_checkout import write_corpus, write_policies  # noqa: E402

EXAMPLES = ROOT / "examples"
PARTS = ("corpus", "corpus-unstable", "corpus-incomplete", "policies")


def generate(target: Path) -> None:
    write_corpus(target / "corpus")
    write_corpus(target / "corpus-unstable", "unstable", executions=2)
    write_corpus(target / "corpus-incomplete", "incomplete")
    write_policies(target / "policies")


def files(root: Path) -> dict[str, bytes]:
    """The generated parts only; anything else in examples/ (such as a README) is not the generator's."""
    return {
        f"{part}/{path.relative_to(root / part).as_posix()}": path.read_bytes()
        for part in PARTS
        for path in sorted((root / part).rglob("*"))
        if path.is_file()
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail instead of writing")
    args = parser.parse_args(argv)
    if args.check:
        with tempfile.TemporaryDirectory(prefix="tellgap-examples-") as scratch:
            generated = Path(scratch) / "examples"
            generate(generated)
            committed, fresh = files(EXAMPLES), files(generated)
        if committed != fresh:
            for name in sorted(set(committed) | set(fresh)):
                if committed.get(name) != fresh.get(name):
                    print(f"examples/{name} differs from the generator's output", file=sys.stderr)
            print("Run: python scripts/regenerate_examples.py", file=sys.stderr)
            return 1
        print(f"examples/ matches the generator ({len(committed)} files)")
        return 0
    generate(EXAMPLES)
    print(f"examples/ rewritten ({len(files(EXAMPLES))} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
