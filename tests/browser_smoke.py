"""Optional offline Chromium smoke test.

Install Python Playwright and its Chromium. From the project root run
    python3 tests/browser_smoke.py dist [--compare ../baseline/dist]
Use --chromium /path/to/chromium for an existing browser binary.
This exercises the Reader in a page backed by local files, not the edge Worker.
"""
import argparse
import hashlib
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


def exercise(browser, root, mobile):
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
        # Stabilize time-dependent clinic labels across the two snapshots.
        page.clock.set_fixed_time("2026-12-12T08:00:00Z")
        page.goto(ORIGIN + "/", wait_until="domcontentloaded")
        search = page.locator("#guide-search-input")
        search.wait_for(state="visible")
        page.evaluate("() => { window.__smokeDocument = true; }")

        def state(path):
            page.wait_for_function("""path => location.pathname === path &&
                document.querySelector('link[rel="canonical"]')?.href === location.origin + path &&
                document.querySelector('main article.medical-guide h1')""", arg=path)
            page.evaluate("() => document.fonts.ready.then(() => true)")
            if not page.evaluate("() => window.__smokeDocument === true"):
                raise AssertionError("Reader unexpectedly performed a full document load")
            if page.locator('link[rel="canonical"]').count() != 1:
                raise AssertionError("Ambiguous canonical")
            text = page.locator("body").inner_text()
            if not text.strip():
                raise AssertionError("Blank body")
            return hashlib.sha256(text.encode()).hexdigest()

        home = state("/")
        results = page.locator("#guide-search-results a")
        search.fill("۱۶۷۴۳۰")
        results.first.wait_for(state="visible")
        if "قزلباش" not in results.first.inner_text():
            raise AssertionError("Physician lookup failed")
        search.press("Escape")
        results.first.wait_for(state="hidden")
        search.fill("پزشک بوتاکس")
        result = page.locator('#guide-search-results a[href^="/botox#"]').first
        result.wait_for(state="visible")
        if mobile:
            result.tap()
        else:
            result.click()
        focused = state("/botox")
        if not page.locator("main article.medical-guide h1").first.inner_text().strip():
            raise AssertionError("Empty article heading")
        page.go_back()
        restored = state("/")
        page.locator("head #homepage-profile-jsonld").wait_for(state="attached")
        if failures:
            raise AssertionError(failures)
        return {"home": home, "focused": focused, "back": restored}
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
                actual = exercise(browser, args.dist.resolve(), mobile)
                if args.compare:
                    previous = exercise(browser, args.compare.resolve(), mobile)
                    if actual != previous:
                        changed = [k for k in actual if actual[k] != previous[k]]
                        raise AssertionError(f"{mode} rendered text changed at {changed}")
                print(mode, "PASS", actual)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
