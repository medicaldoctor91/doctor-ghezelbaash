"""Exercise physical hits on related topics, and verify return-to-top recovery."""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright
from mobile_search import ORIGIN, serve_local, settle

DEST = "/botox-mechanism-indications-and-limitations"
LINK = f'[data-topic-navigation] a[href="{DEST}"]'
TOP = "[data-quick-actions-top]"


def exercise(browser, root, motion, baseline):
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True,
                              has_touch=True, device_scale_factor=2, reduced_motion=motion,
                              service_workers="block")
    ctx.route("**/*", lambda route: serve_local(root, route))
    page = ctx.new_page()
    page.set_default_timeout(90000)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(ORIGIN + "/botox", wait_until="domcontentloaded")
    # WebKit can restore the initial top position after DOMContentLoaded.
    # Complete startup and font layout before placing the topic under the button.
    page.wait_for_load_state("load")
    page.wait_for_function("() => typeof window.guideReaderState === 'function'")
    settle(page)
    link = page.locator(LINK)
    top = page.locator(TOP)
    for width, height in ((320, 568), (430, 932), (390, 844)):
        page.set_viewport_size(dict(width=width, height=height))
        settle(page)
        link.evaluate('a=>a.scrollIntoView({block:"center",behavior:"instant"})')
        page.wait_for_function('s=>document.querySelector(s).dataset.visible==="true"', arg=TOP)
        settle(page)
        link.evaluate("""a=>{
            const t=document.querySelector('[data-quick-actions-top]').getBoundingClientRect();
            const b=a.getBoundingClientRect();
            scrollBy({top:b.y+b.height/2-t.y-t.height/2,behavior:'instant'});
        }""")
        settle(page)
        # A link's centre may miss the button entirely on wider phones.
        # Probe inside the actual intersection, including in baseline mode.
        x, y, hit = link.evaluate("""a=>{
            const t=document.querySelector('[data-quick-actions-top]').getBoundingClientRect();
            const r=a.getBoundingClientRect();
            const left=Math.max(r.left,t.left),right=Math.min(r.right,t.right);
            const top=Math.max(r.top,t.top),bottom=Math.min(r.bottom,t.bottom);
            if(right-left<2||bottom-top<2)throw Error("No testable topic/button overlap");
            const x=Math.round((left+right)/2),y=Math.round((top+bottom)/2);
            return [x,y,document.elementFromPoint(x,y)?.closest('a')?.getAttribute('href')];
        }""")
        print(browser.version, width, height, motion, x, y, hit, flush=True)
        assert hit == ('#main-content' if baseline else DEST), (width, hit)
        if baseline:
            continue
        if width == 390:
            page.touchscreen.tap(x,y)
            page.wait_for_function('path=>location.pathname===path', arg=DEST)
            assert not errors, errors
            break
        # While the pointer yields to the topic, keyboard access stays available.
        top.evaluate('a=>a.focus({preventScroll:true})')
        assert top.evaluate("a=>a===document.activeElement")
        # The opacity transition takes 160 ms unless motion is reduced.
        # Check the actual end state, independent of the runner's frame rate.
        page.wait_for_function("""selector=>{
            const a=document.querySelector(selector);
            return a===document.activeElement && getComputedStyle(a).opacity==="1";
        }""", arg=TOP, timeout=5000)
        top.evaluate('a=>a.blur()')
        page.evaluate('scrollTo({top:1800,behavior:"instant"})')
        settle(page)
        page.wait_for_function("""selector=>{
            const a=document.querySelector(selector),r=a.getBoundingClientRect();
            return getComputedStyle(a).opacity==="1" &&
                a.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
        }""", arg=TOP, timeout=5000)
        top.tap()
        page.wait_for_function('scrollY<120')
    ctx.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--chromium")
    parser.add_argument("--engine", choices=["chromium","webkit"], default="chromium")
    parser.add_argument("--motion", choices=["reduce","no-preference"], default="reduce")
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    with sync_playwright() as pw:
        engine = getattr(pw, args.engine)
        executable = args.chromium if args.engine == "chromium" else engine.executable_path
        browser = engine.launch(executable_path=executable)
        exercise(browser, args.root.resolve(), args.motion, args.baseline)
        browser.close()
