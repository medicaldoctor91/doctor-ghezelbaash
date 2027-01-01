"""Exercise Reader layout and image negotiation against local dist bytes.

Run python tests/mobile_reader.py dist [--chromium /path/to/chrome | --engine webkit].
Use --baseline to record the earlier behavior without enforcing the two fixes.
"""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from mobile_search import ORIGIN, serve_local, settle

ARTICLE = "/out-of-town-aesthetic-patients-iran"
PORTRAIT = ".hero-portrait-media picture img"


def exercise(browser, root, baseline=False, fallback=False):
    errors, requests, mismatches = [], [], []
    summary = dict(engine=browser.browser_type.name, version=browser.version,
                   fallback=fallback, tables=0, mismatches=mismatches, portraits={})

    def serve(route):
        url = route.request.url
        name = Path(urlsplit(url).path).name
        if url.startswith(ORIGIN + "/media/images/physician/saeed-ghezelbash-portrait-"):
            requests.append([name, (root / "media/images/physician" / name).stat().st_size])
        if fallback and url == ORIGIN + "/":
            # Simulate a browser that doesn't support AVIF, in both preload and picture.
            html, changed = re.subn(
                rb'''(?i)(?<=\s)type\s*=\s*(?:"image/avif"|'image/avif'|image/avif(?=[\s>]))''',
                b'type="image/x-unavailable"', (root / "index.html").read_bytes())
            if changed < 2:
                errors.append("Fallback fixture failed to replace both AVIF hints")
            return route.fulfill(body=html, content_type="text/html; charset=utf-8")
        return serve_local(root, route)

    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                              has_touch=True, device_scale_factor=2, service_workers="block",
                              reduced_motion="reduce", locale="fa-IR", timezone_id="Asia/Tehran")
    ctx.route("**/*", serve)
    page = ctx.new_page()
    page.set_default_timeout(180000)
    page.on("pageerror", lambda error: errors.append(str(error)))

    def portrait(label):
        current = page.locator(PORTRAIT).first.evaluate("""async img => {
            await img.decode();
            if (!img.naturalWidth || !img.complete) throw Error('Portrait did not decode');
            return new URL(img.currentSrc).pathname.split('/').pop();
        }""")
        settle(page)
        summary["portraits"][label] = {"current": current, "requests": requests.copy()}
        expected = ".webp" if fallback else ".avif"
        assert current.endswith(expected), (label, current, expected)
        if not baseline:
            assert requests and all(name.endswith(expected) for name, size in requests), (label, requests)
            if label == "home":
                assert [name for name, size in requests] == [current], requests

    def tables(label, count=1):
        settle(page)
        data = page.evaluate("""() => Array.from(document.querySelectorAll('table'), table => {
            const hint = table.querySelector('.table-scroll-hint');
            if (!hint || !table.clientWidth || hint.getAttribute('aria-hidden') !== 'true' ||
                table.tabIndex !== 0 || table.getAttribute('aria-labelledby') !== table.caption.id)
                throw Error('Missing table, hint or accessible name');
            return [table.scrollWidth, table.clientWidth, !!hint.getClientRects().length,
                    getComputedStyle(table).overflowX, table.caption.id];
        })""")
        assert len(data) == count, (label, data)
        summary["tables"] += len(data)
        for width, client, shown, overflow, caption in data:
            if shown != (width > client and overflow in ("auto", "scroll")):
                mismatches.append([label, caption, width, client, shown, overflow])

    def render_chunks():
        # Measure all rows, including lazy off-screen sections.
        page.evaluate("""() => {
            for (const chunk of document.querySelectorAll('.render-chunk'))
                chunk.style.contentVisibility = 'visible';
        }""")

    def wait_for_reader(path):
        page.wait_for_function("path => window.guideReaderState?.().committedPath === path", arg=path)
        assert page.evaluate("window.readerTestToken"), "Reader unexpectedly reloaded"

    try:
        page.goto(ORIGIN + "/", wait_until="domcontentloaded")
        page.wait_for_function("() => !!window.guideReaderState")
        portrait("home")
        assert not errors, errors
        if fallback:
            return summary
        requests.clear()
        page.goto(ORIGIN + ARTICLE, wait_until="domcontentloaded")
        page.wait_for_function("() => !!window.guideReaderState")
        page.evaluate("window.readerTestToken = true")
        for width in (390, 320, 321, 322, 323, 568, 720, 721, 844, 390):
            page.set_viewport_size(dict(width=width, height=844))
            tables(width)
        page.evaluate("document.documentElement.style.fontSize='24px'")
        tables("font24")
        page.evaluate("document.documentElement.style.fontSize=''")
        tables("font16")
        # A collapsed panel must remeasure when it reopens after a resize.
        page.evaluate("""() => {
            const t = document.querySelector('table'), d = document.createElement('details');
            t.before(d); d.append(t);
        }""")
        settle(page)
        page.set_viewport_size(dict(width=320, height=844))
        page.evaluate("document.querySelector('main table').parentElement.open=true")
        tables("reopen")
        page.evaluate("""() => {
            const t = document.querySelector('table'); t.parentElement.replaceWith(t);
        }""")
        page.set_viewport_size(dict(width=390, height=844))
        # A prepared but abandoned view must not fetch the off-screen portrait.
        assert page.evaluate("async () => !!(await window.prepareGuidePage('/'))"), errors
        settle(page)
        summary["prepared"] = requests.copy()
        assert baseline or not requests, requests
        assert page.evaluate("window.expandCompleteGuide()"), errors
        render_chunks()
        tables("expanded", 6)
        for width in (320, 390, 568, 390):
            page.set_viewport_size(dict(width=width, height=844))
            tables(f"expanded{width}", 6)
        page.locator(f'main a[rel~="author"][href="{ORIGIN}/"]').first.evaluate("a=>a.click()")
        wait_for_reader("/")
        portrait("articleToHome")
        page.go_back()
        wait_for_reader(ARTICLE)
        assert page.evaluate("window.guideReaderState().readerMode") == "expanded"
        render_chunks()
        tables("back", 6)
        page.go_forward()
        wait_for_reader("/")
        portrait("forward")
        assert not errors, errors
        assert baseline or not mismatches, mismatches
        return summary
    finally:
        ctx.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--chromium")
    parser.add_argument("--engine", choices=["chromium", "webkit"], default="chromium")
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    with sync_playwright() as pw:
        engine = getattr(pw, args.engine)
        executable = args.chromium if args.engine == "chromium" else engine.executable_path
        browser = engine.launch(executable_path=executable)
        try:
            for fallback in (False, True):
                print(json.dumps(exercise(browser, args.root.resolve(), args.baseline, fallback)), flush=True)
        finally:
            browser.close()
