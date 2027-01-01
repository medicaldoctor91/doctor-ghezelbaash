"""Offline touch targets on dedicated video pages, including a real byte-range seek.

Run with dist --engine chromium or dist --engine webkit. Use --baseline only
for a comparison checkout, to record obstructed controls without failing on them.
"""
import argparse
import json
import mimetypes
import re
from pathlib import Path

from playwright.sync_api import sync_playwright
from browser_smoke import local_file, ORIGIN, MIME
from mobile_search import settle

KURDISH = "kurdish-patient-review"
PREFIX = "/video-saeed-ghezelbash-"
CASES = (
    (375, 667, KURDISH),
    (568, 320, "jalupro-vs-profhilo"),
    (320, 568, "subcision-technique"),
    (390, 844, "thread-lift-workshop"),
    (1366, 768, "thread-lift-workshop"),
)


def serve(root, route):
    path = local_file(root, route.request.url)
    if not path:
        return route.abort()
    mime = MIME.get(path.suffix) or mimetypes.guess_type(str(path))[0]
    request = route.request.headers.get("range")
    if request and path.suffix in (".mp4", ".webm"):
        span = re.fullmatch(r"bytes=(\d+)-(\d*)", request)
        assert span, request
        size = path.stat().st_size
        start = int(span[1])
        end = min(int(span[2]), size - 1) if span[2] else size - 1
        assert start <= end, request
        with path.open("rb") as stream:
            stream.seek(start)
            return route.fulfill(status=206, content_type=mime, body=stream.read(end - start + 1),
                                 headers={"Accept-Ranges": "bytes",
                                          "Content-Range": f"bytes {start}-{end}/{size}"})
    return route.fulfill(path=path, content_type=mime)


MEASURE = """() => {
    const v = document.querySelector('article[data-guide-primary] video');
    const box = v.getBoundingClientRect();
    const bar = document.querySelector('.quick-actions__bar');
    const b = bar.getBoundingClientRect();
    const hits = [.2,.5,.8].map(fraction => {
        const hit = document.elementFromPoint(box.left + box.width*fraction, box.bottom - 20);
        return hit === v ? 'video' : hit?.closest('a')?.className || hit?.tagName || 'offscreen';
    });
    const contact = document.elementFromPoint(b.left+b.width/2, b.top+b.height/2);
    return {width:innerWidth, height:innerHeight, y:scrollY, hits, barHit:bar.contains(contact),
            gap:b.top-box.bottom, top:box.top, bottom:box.bottom, focus:document.activeElement===v,
            seconds:v.currentTime, paused:v.paused, ready:v.readyState, seeking:v.seeking,
            heading:document.querySelector('article[data-guide-primary] h1').getBoundingClientRect().top};
}"""


def exercise(browser, root, baseline, motion, screenshots):
    ctx = browser.new_context(is_mobile=True, has_touch=True, device_scale_factor=1,
                              viewport={"width":375, "height":667}, reduced_motion=motion,
                              service_workers="block")
    ctx.route("**/*", lambda route: serve(root, route))
    errors, failures = [], []
    page = ctx.new_page()
    page.set_default_timeout(120000)
    page.on("pageerror", lambda error: errors.append(str(error)))
    print(browser.browser_type.name, browser.version, motion, flush=True)

    def sample(label, seconds):
        page.wait_for_function("""time => {
            const v=document.querySelector('article[data-guide-primary] video');
            return v===document.activeElement && v.readyState>=2 &&
                !v.seeking && Math.abs(v.currentTime-time)<.15;
        }""", arg=seconds)
        settle(page)
        result = page.evaluate(MEASURE)
        print(json.dumps(dict(case=label, **result)), flush=True)
        assert result["focus"] and result["paused"], result
        if (result["hits"] != ["video"] * 3 or result["top"] < 0 or
                result["gap"] < 6 or not result["barHit"]):
            failures.append(label)
        if screenshots:
            page.screenshot(path=screenshots / (label+".png"))
        return result

    def chapter(second):
        suffix = "?t=" + str(second)
        # Call the real anchor without first asking Playwright to auto-scroll.
        link = 'article[data-guide-primary] a[href="' + PREFIX + KURDISH + suffix + '"]'
        page.locator(link).first.evaluate("a => a.click()")
        page.wait_for_function("s => location.search===s", arg=suffix)

    try:
        for w, h, clip in CASES:
            page.set_viewport_size({"width":w, "height":h})
            page.goto(ORIGIN+PREFIX+clip+"?t=7", wait_until="domcontentloaded")
            data = sample(f"direct-{w}", 7)
            if w == 1366:
                assert data["heading"] >= 0, data

        # A rotation alone must not require reopening the chapter or another seek.
        for w, h, clip in [(320, 568, "jalupro-vs-profhilo"), (375, 667, KURDISH),
                           (390, 844, "subcision-technique"), (375, 667, "thread-lift-workshop")]:
            page.set_viewport_size({"width": w, "height": h})
            target = ORIGIN + PREFIX + clip + "?t=7"
            page.goto(target, wait_until="domcontentloaded")
            sample("portrait-" + clip, 7)
            page.set_viewport_size({"width": h, "height": w})
            settle(page)
            sample("rotated-" + clip, 7)
            assert page.url == target
        # Reading further down must cancel the automatic adjustment.
        if browser.browser_type.name == "webkit":
            # Mobile WebKit has no mouse wheel. Exercise independent scrolling
            # while the player keeps focus, without sending a cancellation event.
            page.evaluate("scrollBy({top:900,behavior:'instant'})")
        else:
            page.mouse.move(12, 100)
            page.mouse.wheel(0, 900)
        page.wait_for_function("() => document.querySelector('article[data-guide-primary] video').getBoundingClientRect().bottom < 0")
        page.set_viewport_size({"width":375, "height":667})
        settle(page)
        assert page.evaluate(MEASURE)["bottom"] < 0, "rotation reset the reading position"

        page.set_viewport_size({"width":375, "height":667})
        page.goto(ORIGIN+PREFIX+KURDISH+"?t=7&utm_source=example", wait_until="domcontentloaded")
        sample("campaign", 7)
        assert page.evaluate("window.expandCompleteGuide()")
        sample("expanded", 7)
        chapter(4)
        sample("chapter", 4)
        assert page.evaluate("window.guideReaderState().readerMode") == "expanded"
        for w, h, seconds in [(568,320,16), (320,568,0), (390,844,4)]:
            page.set_viewport_size({"width":w, "height":h})
            settle(page)
            chapter(seconds)
            sample(f"expanded-{w}", seconds)

        # Set text size before the next chapter, not after its positioning.
        page.goto(ORIGIN+PREFIX+KURDISH, wait_until="domcontentloaded")
        page.wait_for_function("() => !!window.guideReaderState")
        settle(page)
        untimed = page.evaluate(MEASURE)
        print(json.dumps(dict(case="untimed", **untimed)), flush=True)
        assert untimed["seconds"] == 0 and untimed["heading"] >= 0, untimed
        page.evaluate("document.documentElement.style.fontSize='32px'")
        for w, h, seconds in [(480,280,4), (320,480,16), (568,320,4)]:
            page.set_viewport_size({"width":w, "height":h})
            settle(page)
            chapter(seconds)
            sample(f"large-{w}", seconds)
        assert not errors, errors
        print("Obstructed or clipped:", failures, flush=True)
        assert baseline or not failures, failures
    finally:
        ctx.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--chromium")
    parser.add_argument("--engine", choices=["chromium", "webkit"], default="chromium")
    parser.add_argument("--motion", choices=["reduce", "no-preference"], default="no-preference")
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        engine = getattr(pw, args.engine)
        executable = args.chromium if args.engine == "chromium" else engine.executable_path
        browser = engine.launch(executable_path=executable)
        try:
            exercise(browser, args.root.resolve(), args.baseline, args.motion, args.screenshots)
        finally:
            browser.close()
