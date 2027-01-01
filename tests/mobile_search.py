"""Offline hit-testing of search and the contact bar using unmodified browser defaults.

python tests/mobile_search.py dist [--chromium /path/to/chrome] [--engine webkit]
"""
import argparse
import mimetypes
from pathlib import Path
from urllib.parse import unquote, urlsplit

from playwright.sync_api import sync_playwright

ORIGIN = "https://www.ghezelbaash.ir"
FIELD = "#guide-search-input"
LIST = "#guide-search-results"
LINK = LIST + " a[href]"


def serve_local(root, route):
    url = urlsplit(route.request.url)
    if url.scheme == "blob":
        route.continue_()
        return
    path = (root / (unquote(url.path).lstrip("/") or "index.html")).resolve()
    if not path.suffix:
        path = path.with_suffix(".html").resolve()
    if url.scheme + "://" + url.netloc != ORIGIN or root not in path.parents or not path.is_file():
        route.abort()
        return
    route.fulfill(path=path, content_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")


def settle(page):
    page.evaluate("""async () => {
        await document.fonts.ready;
        for(let i = 0; i < 4; i++) await new Promise(requestAnimationFrame);
    }""")


def center(page, selector):
    point = page.evaluate("""s => {
        const el = document.querySelector(s);
        const rect = el.getBoundingClientRect();
        const x = Math.round(rect.left + rect.width / 2);
        const y = Math.round(rect.top + rect.height / 2);
        const hit = document.elementFromPoint(x,y);
        return [x,y,el.contains(hit),hit?.closest('a')?.className || hit?.localName];
    }""", selector)
    assert point[2], (page.viewport_size, selector, point)
    return point[:2]


def idle_controls(page):
    # No user scroll, focus or query may be needed to reach the contact links.
    for width, height, font in [(360, 640, 24), (915, 412, 20), (512, 320, 16),
                                (844, 390, 20), (320, 568, 24), (390, 844, 32),
                                (568, 320, 20), (720, 360, 24), (915, 412, 24)]:
        page.set_viewport_size({"width": width, "height": height})
        page.evaluate("px=>document.documentElement.style.fontSize=px+'px'", font)
        settle(page)
        center(page, FIELD)
        result = page.evaluate("""() => {
            const bar=document.querySelector(".quick-actions__bar");
            const input=document.querySelector("#guide-search-input");
            const hit=[...bar.querySelectorAll("a[href]")].map(a=>{
                const r=a.getBoundingClientRect();
                return a.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
            });
            return [scrollY,input.value,document.activeElement===input,
                    getComputedStyle(bar).opacity,hit];
        }""")
        assert result == [0, "", False, "1", [True]*3], (width, height, font, result)
    # At high text zoom the whole form may be below the first screen.
    # Check the resting contacts and scroll manually until the field also fits.
    for width, height, font in [(568, 320, 24), (667, 375, 24), (360, 640, 32)]:
        page.set_viewport_size({"width": width, "height": height})
        page.evaluate("px=>document.documentElement.style.fontSize=px+'px'", font)
        settle(page)
        bar = page.locator(".quick-actions__bar")
        links = bar.locator("a[href]")
        assert links.count() == 3
        for phase in ("initial", "after scroll"):
            if phase == "after scroll":
                page.evaluate("""() => {
                    const field=document.querySelector("#guide-search-input").getBoundingClientRect();
                    const bar=document.querySelector(".quick-actions__bar").getBoundingClientRect();
                    scrollBy({top:Math.max(0,Math.ceil(field.bottom-bar.top+8)),behavior:"instant"});
                }""")
                settle(page)
                center(page, FIELD)
            assert bar.evaluate("b=>getComputedStyle(b).opacity==='1'")
            for link in links.all():
                assert link.evaluate("""a=>{
                    const r=a.getBoundingClientRect();
                    return a.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
                }"""), (width, height, font, phase)
        page.evaluate("scrollTo({top:0,behavior:'instant'})")
        settle(page)
    print("PASS initial and scrolled search and contact controls")
    page.evaluate("document.documentElement.style.removeProperty('font-size')")


def exercise(browser, root, motion="reduce"):
    ctx = browser.new_context(is_mobile=True, has_touch=True, locale="fa-IR",
                              timezone_id="Asia/Tehran", service_workers="block",
                              viewport={"width":568, "height":320}, reduced_motion=motion)
    ctx.route("**/*", lambda route: serve_local(root, route))
    errors = []
    page = ctx.new_page()
    page.set_default_timeout(75000)
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(ORIGIN + "/", wait_until="domcontentloaded")
    field = page.locator(FIELD)
    field.wait_for(state="visible")
    page.wait_for_load_state("load")
    page.wait_for_function("() => typeof window.guideReaderState === 'function'")
    idle_controls(page)
    links = page.locator(LINK)
    for w, h in [(568,320), (667,375), (844,390), (390,844), (1366,900)]:
        page.set_viewport_size({"width": w, "height": h})
        page.evaluate("() => { document.activeElement.blur(); scrollTo(0,0) }")
        settle(page)
        if w == 568:
            center(page, FIELD)
            center(page, ".quick-actions__item--consultation")
            bar = page.locator(".quick-actions__bar")
            contact = page.locator(".quick-actions__item--consultation")
            contact.evaluate("a=>a.focus({preventScroll:true})")
            assert contact.evaluate("a=>document.activeElement===a")
            assert bar.evaluate("b=>getComputedStyle(b).opacity==='1'")
            center(page, ".quick-actions__item--consultation")
            page.evaluate("() => { document.activeElement.blur(); scrollBy(0,110) }")
            settle(page)
            center(page, ".quick-actions__item--consultation")
            page.evaluate("scrollTo(0,0)")
            settle(page)
        page.touchscreen.tap(*center(page, FIELD))
        page.wait_for_function("s => document.activeElement.matches(s)", arg=FIELD)
        page.keyboard.insert_text("بوتاکس")
        links.first.wait_for(state="visible")
        settle(page)
        center(page, FIELD)
        center(page, LINK)
        assert page.locator(".quick-actions__bar").is_visible(), (w,h,"missing actions")
        center(page, ".quick-actions__item--consultation")
        if h > 800:
            assert page.evaluate("window.scrollY") == 0, (w,h,"unnecessary scroll")
        if w == 568:
            page.keyboard.press("ArrowDown")
            page.keyboard.press("End")
            settle(page)
            assert links.last.evaluate("a=>document.activeElement===a")
            center(page, LINK + ":focus")
            # A narrower layout wraps the text. The focused row must remain
            # visible inside its own scrollport when the number of lines grows.
            for rw,rh in [(375,667), (320,568), (568,320)]:
                page.set_viewport_size({"width":rw,"height":rh})
                settle(page)
                assert links.last.evaluate("a=>document.activeElement===a")
                center(page, LINK + ":focus")
            page.keyboard.press("Home")
            settle(page)
            assert links.first.evaluate("a=>document.activeElement===a")
            center(page, LINK)
            page.keyboard.press("ArrowUp")
            assert field.evaluate("a=>document.activeElement===a")
        assert page.locator(LIST).evaluate("g => (g.scrollTop=g.scrollHeight,g.scrollTop>0)")
        field.fill("فیلر")
        settle(page)
        assert page.locator(LIST).evaluate("g=>g.scrollTop===0"), (w,h,"stale scroll")
        center(page, LINK)
        if w == 390:
            # A wheel or PageDown can scroll away without blurring the field.
            # A height-only change must not return the user to the search.
            page.evaluate("scrollBy({top:1700,behavior:'instant'})")
            settle(page)
            assert field.evaluate("a=>document.activeElement===a")
            assert page.locator(LIST).evaluate("g=>g.getBoundingClientRect().bottom<0")
            previous = page.evaluate("scrollY")
            page.set_viewport_size({"width": w, "height": h-64})
            settle(page)
            assert abs(page.evaluate("scrollY")-previous) < 3, "resize reset the reading position"
            assert page.locator(LIST).evaluate("g=>g.getBoundingClientRect().bottom<0")
        page.keyboard.press("Escape")
        page.locator(LIST).wait_for(state="hidden")
        print("PASS", w, h, motion)
    # Rotate an open search with the field still focused. Use raw touch coordinates,
    # since a locator action can silently scroll a covered target into view.
    field.fill("بوتاکس")
    links.first.wait_for(state="visible")
    page.set_viewport_size({"width": 667, "height": 375})
    settle(page)
    destination = links.first.evaluate("a=>a.pathname+a.hash")
    page.touchscreen.tap(*center(page, LINK))
    page.wait_for_function("d=>location.pathname+location.hash===d", arg=destination)
    assert page.url.startswith(ORIGIN + "/")
    assert not errors, errors
    print("PASS rotation, tap and navigation", destination)
    ctx.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--chromium")
    parser.add_argument("--engine", choices=["chromium","webkit"], default="chromium")
    parser.add_argument("--motion", choices=["reduce","no-preference"], default="reduce")
    args = parser.parse_args()
    with sync_playwright() as pw:
        engine = getattr(pw, args.engine)
        executable = args.chromium if args.engine == "chromium" else engine.executable_path
        browser = engine.launch(executable_path=executable)
        exercise(browser, args.root.resolve(), args.motion)
        browser.close()
