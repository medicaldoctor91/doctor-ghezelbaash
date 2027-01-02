"""Offline Chromium checks for late video data and restoring the user's position."""
import argparse
import json
from pathlib import Path
import re

from playwright.sync_api import sync_playwright
from mobile_video import ORIGIN, PREFIX, KURDISH, serve, settle, MEASURE


def check(browser, root):
    errors, held = [], []
    ctx = browser.new_context(viewport={"width":375, "height":667}, is_mobile=True,
                              has_touch=True, service_workers="block", reduced_motion="reduce")
    ctx.route("**/*", lambda route: serve(root, route))
    page = ctx.new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_default_timeout(90000)
    media = re.compile(r"\.(webm|mp4)$")
    first = ORIGIN+PREFIX+KURDISH+"?t=7"
    block = True

    def intercept(route):
        if block:
            held.append(route)
        else:
            serve(root, route)

    def seek(seconds):
        page.wait_for_function("""seconds => {
            const v = document.querySelector('article[data-guide-primary] video');
            return v.readyState>=2 && !v.seeking && Math.abs(v.currentTime-seconds)<.15;
        }""", arg=seconds)
        settle(page)

    def position():
        settle(page)
        return page.evaluate("scrollY")

    try:
        page.route(media, intercept)
        with page.expect_request(media):
            page.goto(first, wait_until="domcontentloaded")
        page.wait_for_function("() => document.activeElement?.tagName==='VIDEO'")
        settle(page)
        initial = page.evaluate(MEASURE)
        assert held and initial["ready"] == 0 and initial["focus"], initial
        assert initial["gap"] >= 6 and initial["hits"] == ["video"]*3, initial
        page.mouse.move(12, 254)
        page.mouse.wheel(0, 600)
        page.wait_for_function("y => scrollY > y+450", arg=initial["y"])
        before = position()
        block = False
        for route in held:
            serve(root, route)
        seek(7)
        after = position()
        print(json.dumps(dict(start=initial["y"], beforeData=before, afterData=after, url=page.url)))
        assert abs(before-after) <= 2 and page.url == first, (initial, before, after)
        page.evaluate("() => {window.videoNavigationProbe=true; window.saveGuideScrollState()}")
        second = PREFIX+KURDISH+"?t=4"
        page.locator(f'article[data-guide-primary] a[href="{second}"]').first.evaluate("a=>a.click()")
        page.wait_for_function("path => location.pathname+location.search===path", arg=second)
        seek(4)
        targeted = page.evaluate(MEASURE)
        assert targeted["gap"] >= 6 and targeted["hits"] == ["video"]*3, targeted
        page.go_back()
        page.wait_for_function("url => location.href===url", arg=first)
        seek(7)
        page.wait_for_function("y => Math.abs(scrollY-y)<=2", arg=after)
        back = position()
        page.go_forward()
        page.wait_for_function("path => location.pathname+location.search===path", arg=second)
        seek(4)
        page.wait_for_function("y => Math.abs(scrollY-y)<=2", arg=targeted["y"])
        forward = position()
        print(json.dumps(dict(saved=after, back=back, target=targeted["y"], forward=forward)))
        assert abs(back-after)<=2 and abs(forward-targeted["y"])<=2
        assert page.evaluate("window.videoNavigationProbe") and not errors, errors
    finally:
        ctx.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--chromium")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium)
        try:
            check(browser, args.root.resolve())
        finally:
            browser.close()
