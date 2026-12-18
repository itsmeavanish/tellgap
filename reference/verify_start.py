"""Run the self-contained starter checks. Opt in to the future --base contract with --milestone-1."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
EXAMPLES = ROOT / "examples"
POLICIES = {"full": "examples/full.json", "current": "policy.json",
            "proposal": "proposed.json", "alternate": "examples/alternate.json"}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check(observed, expected, label):
    if observed != expected:
        raise RuntimeError(f"{label}\nExpected {expected!r}\nReceived {observed!r}")


def cli(policy, loss, *extra):
    return subprocess.run([sys.executable, "tracegap.py", "cases", policy,
                           "--loss", str(loss), *extra],
                          cwd=ROOT, text=True, encoding="utf-8", capture_output=True, timeout=45)


def initial_checks():
    subprocess.run([sys.executable, "-m", "unittest", "-q"], cwd=ROOT,
                   check=True, timeout=120)
    for name, policy in POLICIES.items():
        for loss in (0, 1):
            prefix = f"{name}-loss{loss}"
            expected = read_json(EXAMPLES / "expected" / (prefix + ".json"))
            result = cli(policy, loss)
            check(result.returncode, int(bool(expected["new_blind_pairs"])),
                  prefix + " exit code " + result.stderr)
            actual = json.loads(result.stdout)
            for key, value in expected.items():
                check(actual[key], value, f"{prefix} field {key}")
            print(f"OK  {prefix:20}  {len(actual['new_blind_pairs']):2} new pairs vs full evidence")
    text = (ROOT / "TraceGap.html").read_text(encoding="utf-8")
    match = re.search(r'<script id="runs" type="application/json">(.*?)</script>', text, re.S)
    if match is None:
        raise RuntimeError("Missing embedded demo dataset")
    data = json.loads(match.group(1))
    import tracegap
    samples = tracegap.read_cases(ROOT / "cases")
    check(data["runs"], {s.label: dict(s.counts) for s in samples}, "HTML scenario counts")
    check(data["drop"], read_json(ROOT / "proposed.json")["drop"], "HTML drop list")
    check(data["cost"], tracegap.audit(samples, set())["event_record_bytes"], "HTML costs")
    print("OK  Embedded report data matches the bundled fixtures.")


def milestone_one():
    targets = read_json(EXAMPLES / "comparison-targets.json")
    for index, row in enumerate(targets, start=1):
        base, candidate, loss = row["base"], row["candidate"], row["loss"]
        label = f"Case {index} | {base} -> {candidate} | loss {loss}"
        result = cli(candidate, loss, "--base", base)
        if "unrecognized arguments: --base" in result.stderr:
            raise RuntimeError("The --base feature is still pending. This is expected in the starter.")
        check(result.returncode, row["exit_code"], label + " exit code " + result.stderr)
        actual = json.loads(result.stdout)
        for key in ("base_blind_pairs", "candidate_blind_pairs", "persistent_blind_pairs",
                    "resolved_blind_pairs", "retain", "extra_record_bytes", "policy_after_repair"):
            check(actual[key], row[key], label + " field " + key)
        check([w["pair"] for w in actual["new_blind_pairs"]], row["new_pairs"], label + " new pairs")
        check(actual["loss_per_run"], loss, label + " loss")
        check(actual["cross_label_pairs"], 66, label + " comparisons")
        for witness in actual["new_blind_pairs"]:
            if not {"pair", "common_counts", "removed_differences"} <= witness.keys():
                raise RuntimeError(label + " missing witness evidence")
        with tempfile.TemporaryDirectory() as tmp:
            patch = Path(tmp) / "repair.json"
            patch.write_text(json.dumps(actual["policy_after_repair"]), encoding="utf-8")
            retry = cli(str(patch), loss, "--base", base)
            check(retry.returncode, 0, label + " repaired policy " + retry.stderr)
            check(json.loads(retry.stdout)["new_blind_pairs"], [], label + " repaired pairs")
        print("OK ", label)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--milestone-1", action="store_true", help="Also check the proposed --base feature")
    args = parser.parse_args()
    initial_checks()
    if args.milestone_1:
        milestone_one()
    print("All requested checks passed.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f"Check failed. {exc}")
