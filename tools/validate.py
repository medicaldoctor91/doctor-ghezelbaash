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
    parser.add_argument("--semantic-upgrade", action="store_true",
                        help="With --compare-visible, verify this markup-only upgrade against the same baseline.")
    parser.add_argument("--headers", type=int,
                        help="Simulated HTTP response headers in bytes for --semantic-upgrade (default 4096)")
    args = parser.parse_args()
    if args.semantic_upgrade and not args.compare_visible:
        parser.error("--semantic-upgrade needs --compare-visible with a separate baseline")
    if args.headers is not None and (not args.semantic_upgrade or not 0 <= args.headers < 2_000_000):
        parser.error("--headers requires --semantic-upgrade and a value from 0 to 1999999")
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
    if args.semantic_upgrade:
        headers = str(4096 if args.headers is None else args.headers)
        commands[1:1] = [
            [py, "tools/check_upgrade.py", "dist", "--previous", *prior, "--headers", headers],
            [py, "tools/check_home_fetch.py", "dist", "--headers", headers],
        ]
    else:
        # The upgrade comparison already inspects every public page.
        commands.insert(1, [py, "tools/page_identity.py", "dist"])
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
