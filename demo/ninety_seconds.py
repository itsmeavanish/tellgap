"""A teleprompter for recording the ninety-second demonstration (``docs/demo.md``).

    python demo/ninety_seconds.py [--real-corpus DIR] [--auto]

Each beat clears the screen, says what to show and what to say, runs its command
through the real ``tellgap``, and waits for Enter. ``--real-corpus`` points at a
corpus of recorded OpenTelemetry Demo spans (see ``experiments/real-data-slice``);
without it the real-data beat is skipped. ``--auto`` does not pause, for a dry run.

Run it with the interpreter that has tellgap installed, for example
``.venv/Scripts/python.exe demo/ninety_seconds.py``.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICIES = ROOT / "examples" / "policies"
TELLGAP = [sys.executable, "-m", "tellgap.cli"]

CLOSING = "A pass means no collision on this corpus. A fail is a reproducible witness."

BEATS = [
    {
        "title": "The problem",
        "say": "Someone drops a noisy span from the traces to cut cost. Weeks later, two causes of the "
        "same outage look identical, and nobody could have checked that in review, because checking "
        "it means replaying known failures.",
    },
    {
        "title": "The change",
        "say": "Here is the whole change: one rule that drops the payment provider call.",
        "show": str(POLICIES / "drop-provider-call.json"),
    },
    {
        "title": "The check fails",
        "say": "TellGap replays recorded failures under both versions of the telemetry. A declined card "
        "and an unreachable provider are now indistinguishable. It names the two traces and shows what "
        "each looked like before. Exit code 1.",
        "command": [
            "check",
            "examples/corpus",
            "--base",
            "examples/policies/baseline.json",
            "--candidate",
            "examples/policies/drop-provider-call.json",
        ],
        "expect": 1,
    },
    {
        "title": "A cost cut that loses nothing passes",
        "say": "The check says which rule to give back. Keep the cut where nothing compared depends on "
        "it, drop the receipt email instead, and the check passes. Exit code 0.",
        "command": [
            "check",
            "examples/corpus",
            "--base",
            "examples/policies/baseline.json",
            "--candidate",
            "examples/policies/drop-email.json",
        ],
        "expect": 0,
    },
    {
        "title": "The same check on real spans",
        "real": True,
        "say": "This is not the toy any more. Real OpenTelemetry Demo spans: three scenarios, five runs "
        "of twenty checkouts each, and every run repeats exactly. Dropping the payment and edge spans "
        "makes the two failure scenarios collide on all hundred traces. The cheapest rule to give back "
        "is named, with its cost.",
        "expect": 1,
    },
    {
        "title": "It runs on pull requests",
        "say": "It runs as a pull-request check. This is the repository's own check rejecting a change "
        "and passing after the fix. The base comes from an exact commit, and nothing leaves the machine.",
        "links": [
            "https://github.com/itsmeavanish/tellgap/pull/1",
            "https://github.com/itsmeavanish/tellgap",
        ],
    },
    {"title": "The scope", "say": CLOSING},
]


def enable_ansi() -> None:
    if sys.stdout.isatty():
        if sys.platform == "win32":
            import ctypes

            kernel32 = ctypes.windll.kernel32
            kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)


def clear(auto: bool) -> None:
    if not auto and sys.stdout.isatty():
        sys.stdout.write("\033[2J\033[H")


def header(number: int, total: int, beat: dict, auto: bool) -> None:
    clear(auto)
    print("=" * 78)
    print(f"BEAT {number} OF {total}: {beat['title'].upper()}")
    print("=" * 78)
    print()
    print("SAY:")
    for line in wrap(beat["say"]):
        print(f"  {line}")
    print()


def wrap(text: str, width: int = 72) -> list[str]:
    words, lines, current = text.split(), [], ""
    for word in words:
        if len(current) + len(word) + 1 > width and current:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    return lines + [current]


def tellgap(arguments: list[str], display: str | None = None, cwd: Path = ROOT) -> int:
    """Run tellgap; ``display`` replaces the command line shown, when it holds scratch paths."""
    print(f"$ {display or 'tellgap ' + ' '.join(arguments)}")
    print("-" * 78)
    completed = subprocess.run(
        TELLGAP + arguments, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    sys.stdout.write(completed.stdout)
    if completed.stderr:
        sys.stdout.write(completed.stderr)
    print("-" * 78)
    return completed.returncode


def real_corpus_beat(corpus: Path) -> int:
    """Run the failing real-data policy on a corpus built by experiments/real-data-slice."""
    with tempfile.TemporaryDirectory(prefix="tellgap-demo-") as scratch:
        empty = Path(scratch) / "empty.json"
        empty.write_text(json.dumps({"schema_version": "1.0", "rules": []}), encoding="utf-8")
        breaking = Path(scratch) / "drop-payment-and-edge.json"
        breaking.write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "rules": [
                        {"id": "drop-payment", "kind": "drop_spans", "when": {"service": ["payment"]}},
                        {"id": "drop-frontend", "kind": "drop_spans", "when": {"service": ["frontend"]}},
                        {"id": "drop-frontend-proxy", "kind": "drop_spans", "when": {"service": ["frontend-proxy"]}},
                    ],
                }
            ),
            encoding="utf-8",
        )
        return tellgap(
            ["check", str(corpus), "--base", str(empty), "--candidate", str(breaking), "--cost-mode", "volume"],
            display="tellgap check <real corpus> --base empty.json --candidate drop-payment-and-edge.json --cost-mode volume",
        )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Teleprompter for the ninety-second TellGap demonstration.")
    parser.add_argument("--real-corpus", type=Path, help="a corpus of recorded OpenTelemetry Demo spans")
    parser.add_argument("--auto", action="store_true", help="no pauses and no screen clearing")
    parser.add_argument("--from-beat", type=int, default=1, help="start here")
    args = parser.parse_args(argv)
    enable_ansi()
    if not args.auto:
        print("Recording tips: largest readable font, a window about 100 characters wide, one beat per take.")
        print("Press Enter after each beat. Ctrl+C stops. Start recording, then press Enter.")
        input()
    problems = 0
    for number, beat in enumerate(BEATS, start=1):
        if number < args.from_beat:
            continue
        if beat.get("real") and not args.real_corpus:
            skipped = {**beat, "say": beat["say"] + " (Skipped: pass --real-corpus DIR.)"}
            header(number, len(BEATS), skipped, args.auto)
            continue
        header(number, len(BEATS), beat, args.auto)
        if beat.get("show"):
            print(f"$ cat {Path(beat['show']).name}")
            print(Path(beat["show"]).read_text(encoding="utf-8"))
        code = None
        if beat.get("command"):
            code = tellgap(beat["command"])
        elif beat.get("real"):
            code = real_corpus_beat(args.real_corpus)
        for link in beat.get("links", []):
            print(link)
        if code is not None:
            print(f"exit code {code}" + ("" if code == beat["expect"] else f"   UNEXPECTED, expected {beat['expect']}"))
            problems += code != beat["expect"]
        print()
        if not args.auto:
            input("[Enter] next beat  ")
    if problems:
        print(f"{problems} beat(s) did not print what the storyboard expects.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
