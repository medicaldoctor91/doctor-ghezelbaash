"""Run read-only checks. Optional comparison is scoped to the change under review."""
import argparse
from pathlib import Path
import subprocess
import sys

from quality import snapshot

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare-visible", type=Path, help="Same HTML routes and static UI as this earlier dist")
    parser.add_argument("--expected-manifest-sha256", help="Bind this check to one reviewed release")
    args = parser.parse_args()
    py = sys.executable
    expected = ["--expected-manifest-sha256", args.expected_manifest_sha256] if args.expected_manifest_sha256 else []
    prior = [str(args.compare_visible.resolve())] if args.compare_visible else []
    before = snapshot(ROOT / "dist")
    commands = [
        [py, "tools/verify_dist.py", "dist", *expected],
        [py, "tools/seal.py", "dist"],
        [py, "tools/check_dist_dependencies.py", "dist"],
        [py, "tools/pin_reader_search.py", "dist"],
        [py, "tools/pages.py", "dist"] + (["--compare-visible", *prior] if prior else []),
        [py, "tools/relationships.py", "dist"],
        [py, "tools/microdata.py", "dist"],
        [py, "tools/evidence.py", "dist"],
        [py, "tools/semantic.py", "dist"],
        [py, "-m", "unittest", "discover", "-s", "tests"],
        ["node", "--test", "tests/worker.test.mjs"],
        ["node", "--test", "tests/reader.test.mjs"],
        ["node", "tests/range_matrix.mjs"],
        ["node", "tests/conditional_matrix.mjs", "dist"],
        [py, "tools/quality.py", "dist"] + (["--previous", *prior] if prior else []),
    ]
    try:
        for command in commands:
            print("+", *command, flush=True)
            subprocess.run(command, check=True, cwd=ROOT)
    finally:
        if snapshot(ROOT / "dist") != before:
            raise RuntimeError("Payload changed during validation")
    print("PASS. No payload bytes changed during validation.")


if __name__ == "__main__":
    main()
