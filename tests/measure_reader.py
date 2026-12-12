"""Measure ranked links in two local copies with Chromium. No network or site edits."""
import argparse
import json
import mimetypes
from pathlib import Path
import sys
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from browser_smoke import ORIGIN, MIME, local_file

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from tools.measure_selection import cases
from tools.measure_phrasing import CASES


def read_results(browser, root, queries, mobile):
    viewport = dict(width=390, height=844) if mobile else dict(width=1366, height=900)
    context = browser.new_context(viewport=viewport, is_mobile=mobile, has_touch=mobile,
                                  reduced_motion="reduce", service_workers="block")
    errors = []

    def serve(route):
        path = local_file(root, route.request.url)
        if path is None:
            errors.append(route.request.url)
            return route.abort()
        mime = MIME.get(path.suffix) or mimetypes.guess_type(str(path))[0]
        route.fulfill(path=path, content_type=mime or "application/octet-stream")

    try:
        context.route("**/*", serve)
        page = context.new_page()
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(ORIGIN + "/")
        box = page.get_by_role("searchbox").first
        results = page.locator("#guide-search-results a[href]:visible")
        box.fill("بوتاکس")
        results.first.wait_for(state="visible")
        answers = {}
        for query in queries:
            box.fill(query)
            page.locator('#guide-search[aria-busy="true"]').wait_for(state="hidden")
            answers[query] = results.evaluate_all("rows => rows.map(a => [a.pathname + a.hash, a.innerText])")
        if errors:
            raise RuntimeError(errors)
        return answers
    finally:
        context.close()


def report(name, rows, left, right, detail):
    sections = name != "pages"
    print(name, len(rows), "queries")
    for mode in (["page", "section"] if sections else ["page"]):
        def key(href):
            return href if mode == "section" else urlsplit(href).path

        def hits(results):
            return {q for q, valid in rows.items() if results[q] and
                    key(results[q][0][0]) in {key(path) for path in valid}}

        before, after = hits(left), hits(right)
        print(mode, len(before), "->", len(after), "gains", len(after-before), "losses", len(before-after))
        if detail:
            for q in rows:
                if q not in after:
                    print("lost" if q in before else "miss", q, "=>", right[q][0][0] if right[q] else "(empty)")
    print("empty", sum(not left[q] for q in rows), "->", sum(not right[q] for q in rows),
          "changed result lists", sum(left[q] != right[q] for q in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--mobile", action="store_true")
    parser.add_argument("--misses", action="store_true")
    parser.add_argument("--chromium")
    args = parser.parse_args()
    pages = {q: ["/" + slug] for _, _, slug, q in cases()}
    pages.update({q: ["/" + slug] for _, slug, q in CASES})
    suites = {"pages": pages}
    for group, rows in json.loads((HERE / "reader_sections.json").read_text(encoding="utf-8")).items():
        suites[group] = {r["q"]: r["acceptable"] for r in rows}
        if len(suites[group]) != len(rows):
            raise ValueError(f"Duplicate query in {group}")
    queries = [q for rows in suites.values() for q in rows]
    if len(queries) != len(set(queries)):
        raise ValueError("Query overlap between suites")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium)
        print("Chromium", browser.version, "mobile" if args.mobile else "desktop")
        left, right = [read_results(browser, path.resolve(), queries, args.mobile)
                       for path in (args.before, args.after)]
        browser.close()
    for name, rows in suites.items():
        report(name, rows, left, right, args.misses)


if __name__ == "__main__":
    main()
