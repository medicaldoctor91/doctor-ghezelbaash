"""Optional offline Chromium smoke test.

Install Python Playwright and its Chromium. From the project root run
    python3 tests/browser_smoke.py dist [--compare ../baseline/dist]
Use --chromium /path/to/chromium for an existing browser binary.
This exercises the Reader in a page backed by local files, not the edge Worker.
"""
import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
import mimetypes
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright

ORIGIN = "https://www.ghezelbaash.ir"
MIME = {".js": "text/javascript", ".html": "text/html; charset=utf-8",
        ".json": "application/json", ".css": "text/css", ".avif": "image/avif"}


def local_file(root, url):
    parts = urlsplit(url)
    if (parts.scheme, parts.netloc) != ("https", "www.ghezelbaash.ir"):
        return None
    name = unquote(parts.path).lstrip("/") or "index.html"
    path = (root / name).resolve()
    if not path.suffix:
        path = path.with_suffix(".html").resolve()
    return path if root in path.parents and path.is_file() else None


def home_metadata(page):
    """Compare each live Home state to direct entry, independent of script IDs or order."""
    scripts = page.locator('script[type="application/ld+json"], script[type="application/json"]')
    payloads = scripts.evaluate_all("nodes => nodes.map(n => [n.type, n.textContent])")
    active = []
    fingerprints = []

    def canonical(obj):
        return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))

    def items(value):
        return value if isinstance(value, list) else [value]

    for kind, raw in payloads:
        if not raw.strip():
            continue
        doc = json.loads(raw)
        if kind == "application/json" and not (isinstance(doc, dict) and "@graph" in doc):
            continue
        # The Reader may serialize fields in a different order. The information
        # itself, including the machine graph when present, must be restored.
        if isinstance(doc, dict) and isinstance(doc.get("@graph"), list):
            doc["@graph"].sort(key=canonical)
        fingerprints.append((kind, hashlib.sha256(canonical(doc).encode()).hexdigest()))
        if kind == "application/ld+json":
            active.extend(items(doc))

    def nodes(value):
        if isinstance(value, list):
            for part in value:
                yield from nodes(part)
        elif isinstance(value, dict):
            yield value
            for key, child in value.items():
                if key != "@context":
                    yield from nodes(child)

    def typed(node, name):
        return any(str(t).rsplit("/", 1)[-1].rsplit(":", 1)[-1] == name
                   for t in items(node.get("@type")))

    entries = list(nodes(active))
    people = {node.get("@id") for node in entries if typed(node, "Person")
              or typed(node, "IndividualPhysician")} - {None}
    subjects = [person for node in entries if typed(node, "ProfilePage")
                for person in items(node.get("mainEntity"))]
    if not any((isinstance(person, dict) and
                (typed(person, "Person") or typed(person, "IndividualPhysician")
                 or person.get("@id") in people))
               or (isinstance(person, str) and person in people) for person in subjects):
        raise AssertionError("Home has no active ProfilePage linked to a person")
    return sorted(fingerprints)


def exercise(browser, root, mobile, comparison_time=None):
    viewport = dict(width=390, height=844) if mobile else dict(width=1366, height=900)
    failures = []

    def serve(route):
        path = local_file(root, route.request.url)
        if path is None:
            failures.append(f"Unavailable resource: {route.request.url}")
            route.abort()
            return
        mime = MIME.get(path.suffix) or mimetypes.guess_type(str(path))[0]
        route.fulfill(path=path, content_type=mime or "application/octet-stream")

    ctx = browser.new_context(viewport=viewport, is_mobile=mobile, has_touch=mobile,
                              service_workers="block", reduced_motion="reduce",
                              locale="fa-IR", timezone_id="Asia/Tehran")
    try:
        ctx.route("**/*", serve)
        page = ctx.new_page()
        page.set_default_timeout(20000)
        page.on("pageerror", lambda error: failures.append(str(error)))
        if comparison_time is not None:
            # Stabilize time-dependent clinic labels only in a two-version comparison.
            page.clock.set_fixed_time(comparison_time)

        def enter(path):
            page.goto(ORIGIN + path, wait_until="domcontentloaded")
            page.evaluate("() => { window.__smokeDocument = true; }")

        def state(path):
            page.wait_for_function("""path => location.pathname === path &&
                document.querySelector('link[rel="canonical"]')?.href === location.origin + path &&
                document.querySelector('main h1')""", arg=path)
            page.evaluate("() => document.fonts.ready.then(() => true)")
            if not page.evaluate("() => window.__smokeDocument === true"):
                raise AssertionError("Reader unexpectedly performed a full document load")
            if page.locator('link[rel="canonical"]').count() != 1:
                raise AssertionError("Ambiguous canonical")
            heading = page.locator("main h1").first
            heading.wait_for(state="visible")
            expected = "قزلباش" if path == "/" else "بوتاکس"
            if expected not in heading.inner_text():
                raise AssertionError(f"Wrong article shown for {path}")
            return hashlib.sha256(page.locator("body").inner_text().encode()).hexdigest()

        def activate(link):
            if mobile:
                link.tap()
            else:
                link.click()

        enter("/")
        search = page.get_by_role("searchbox").first
        search.wait_for(state="visible")
        snapshots = {"home": state("/")}
        original = home_metadata(page)
        controlled = search.get_attribute("aria-controls")
        region = (page.locator(f'[id={json.dumps(controlled)}]') if controlled
                  else page.locator('search, [role="search"]'))
        results = region.locator("a[href]")

        def query(value, expected):
            search.fill(value)
            match = results.filter(has_text=expected).first
            match.wait_for(state="visible")
            return match

        def clear():
            search.press("Escape")
            results.first.wait_for(state="hidden")

        for term in ("۱۶۷۴۳۰", "Dr. Saeed Ghezelbash"):
            query(term, "قزلباش")
            clear()
        query("دکتر سعید قزلباش فیلر", "فیلر")
        clear()
        query("بوتاكس", "بوتاکس")
        clear()
        query("پزشک بوتاکس", "بوتاکس")
        result = region.locator('a[href="/botox"], a[href^="/botox#"], '
                                f'a[href="{ORIGIN}/botox"], a[href^="{ORIGIN}/botox#"]').first
        result.wait_for(state="visible")
        activate(result)
        snapshots["focused"] = state("/botox")
        page.go_back()
        snapshots["back"] = state("/")
        if home_metadata(page) != original:
            raise AssertionError("Home metadata changed after browser Back")

        # A fresh article has no cached Home document. Expanding the guide
        # before following the author link exercises the deferred Home metadata.
        enter("/botox")
        snapshots["direct_article"] = state("/botox")
        main = page.locator("main")
        expand = main.get_by_role("link", name=re.compile("راهنمای کامل")).first
        activate(expand)
        main.get_by_role("link", name=re.compile("بازگشت به مقاله")).first.wait_for()
        author = main.locator(f'a[href="{ORIGIN}/"], a[href="/"]').filter(has_text="قزلباش").first
        # Expansion restores the prior reading position asynchronously. Wait
        # until the page is idle before scrolling a different link into view.
        page.evaluate("() => window.completeGuideReady ?? document.fonts.ready")
        author.evaluate("link => link.scrollIntoView({block: 'center', behavior: 'instant'})")
        page.wait_for_function("""() => {
            const a = document.querySelector('main a[rel~="author"]');
            if (!a) return true;
            const b = a.getBoundingClientRect();
            return !a.closest('[aria-busy="true"]') && b.width > 0;
        }""")
        activate(author)
        snapshots["article_to_home"] = state("/")
        if home_metadata(page) != original:
            raise AssertionError("Reader restored stale or incomplete Home metadata")
        if failures:
            raise AssertionError(failures)
        return snapshots
    finally:
        ctx.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, nargs="?", default=Path("dist"))
    parser.add_argument("--compare", type=Path)
    parser.add_argument("--chromium", type=str)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium, headless=True)
        try:
            for mobile in (False, True):
                mode = "mobile" if mobile else "desktop"
                now = datetime.now(timezone.utc) if args.compare else None
                actual = exercise(browser, args.dist.resolve(), mobile, now)
                if args.compare:
                    previous = exercise(browser, args.compare.resolve(), mobile, now)
                    if actual != previous:
                        changed = [k for k in actual if actual[k] != previous[k]]
                        raise AssertionError(f"{mode} rendered text changed at {changed}")
                print(mode, "PASS", actual)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
