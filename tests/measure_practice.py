"""Compare rank-one practice lookups in two local distributions in Chromium."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from measure_reader import read_results
from tools.measure_selection import cases
from tools.measure_phrasing import CASES

HERE = Path(__file__).resolve().parent


def normalized(text):
    table = str.maketrans("يىكأإٱ۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "ییکااا01234567890123456789")
    return re.sub(r"[\W_ـ]+", "", unicodedata.normalize("NFKC", text).casefold().translate(table))


def compare(rows, left, right):
    totals = defaultdict(lambda: dict(n=0, before=0, after=0, gains=0, losses=0, empty=0, changes=0))
    for suite, group, query, targets in rows:
        negative = suite.endswith("negative")
        old, new = (urlsplit(result[query][0][0]).path if result[query] else "" for result in (left, right))
        a, b = old in targets, new in targets
        for name in [suite, suite + "/" + group]:
            counts = totals[name]
            counts["n"] += 1
            counts["before"] += a
            counts["after"] += b
            counts["gains"] += (b and not a) if not negative else (a and not b)
            counts["losses"] += (a and not b) if not negative else (b and not a)
            counts["empty"] += not new
            counts["changes"] += left[query] != right[query]
        if negative == b:
            print("forbidden" if negative else "miss", suite, group, query, "->", new or "(empty)")
    print("For negative groups, before and after count forbidden first destinations (lower is better).")
    for name in sorted(totals):
        print(name, totals[name])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("before", type=Path)
    cli.add_argument("after", type=Path)
    cli.add_argument("--chromium")
    args = cli.parse_args()
    rows = json.loads((HERE / "practice_queries.json").read_text(encoding="utf-8"))
    queries = [row[2] for row in rows]
    previous = [q for _, _, _, q in cases()] + [q for _, _, q in CASES]
    sections = json.loads((HERE / "reader_sections.json").read_text(encoding="utf-8"))
    previous.extend(r["q"] for group in sections.values() for r in group)
    development = {normalized(q) for q in previous}
    development.update(normalized(q) for suite, _, q, _ in rows if not suite.startswith("unseen"))
    reserved = [normalized(q) for suite, _, q, _ in rows if suite.startswith("unseen")]
    if development.intersection(reserved) or len(reserved) != len(set(reserved)):
        raise ValueError("Duplicate held-out query")
    if len(set(queries)) != len(queries):
        raise ValueError("Duplicate query")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium)
        results = {}
        for mobile in (False, True):
            results[mobile] = [read_results(browser, path.resolve(), queries, mobile)
                               for path in (args.before, args.after)]
        print(browser.version, len(queries), "queries per distribution per viewport")
        browser.close()
    if results[False] != results[True]:
        raise ValueError("Different results at mobile and desktop widths")
    compare(rows, *results[False])


if __name__ == "__main__":
    main()
