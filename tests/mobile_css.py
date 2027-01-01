"""Check action hit targets, clinic telephone reflow and transcript keyboard focus.

Run python tests/mobile_css.py dist [--engine webkit | --chromium /path/to/chrome].
Use --baseline --log /path/outside/dist.json to record the uncorrected version.
No contact URI is followed. Text enlargement sets root font size, not browser zoom.
"""
import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from mobile_search import ORIGIN, serve_local

CLINIC = "/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah"
VIDEO = "/video-saeed-ghezelbash-subcision-technique"
LANGUAGES = ("/botox", "/aesthetic-guide-en", "/aesthetic-guide-ar-iq", "/aesthetic-guide-ckb-iq")
SIZES = [(320, 568), (375, 667), (390, 844), (430, 932), (480, 800), (481, 800),
         (568, 320), (720, 420), (721, 420), (768, 400), (769, 400), (844, 390),
         (1024, 768), (1440, 900)]

# Sample both ends of each rendered line. A larger box or a centered tap alone
# cannot establish that the last few letters still trigger the intended action.
ACTIONS = """bar => {
    const result = {};
    for (const link of bar.querySelectorAll("a[data-quick-action]")) {
        const label = link.querySelector("[data-quick-action-label]");
        const box = link.getBoundingClientRect();
        const range = document.createRange();
        range.selectNodeContents(label);
        const lines = [...range.getClientRects()].filter(q => q.width > 0);
        const spill = Math.max(0, ...lines.map(q => Math.max(box.left-q.left, q.right-box.right)));
        const own = lines.every(q => {
            const dx = Math.min(1, q.width/2);
            return [q.left+dx, q.right-dx].every(x =>
                link.contains(document.elementFromPoint(x,(q.top+q.bottom)/2)));
        });
        // A text node can receive the tap while white glyphs extend past
        // the green background. Probe inside the first and last lines.
        const radius = Math.min(box.width/2, box.height/2,
            parseFloat(getComputedStyle(link).borderTopLeftRadius));
        const painted = lines.every(q => [q.y+q.height*.3, q.y+q.height*.7].every(y => {
            const dy = Math.max(0, radius-Math.min(y-box.top, box.bottom-y));
            const dx = Math.max(0, radius-Math.min(q.left-box.left, box.right-q.right));
            return Math.hypot(dx,dy) <= radius+1;
        }));
        result[link.dataset.quickAction] = {
            painted,
            spill, own, lines: lines.length, text: label.innerText.trim(),
            href: link.href, height: box.height
        };
    }
    return result;
}"""

PHONE = """a => {
    const box = a.closest("dd").getBoundingClientRect();
    const range = document.createRange();
    range.selectNodeContents(a);
    const lines = [...range.getClientRects()].filter(q => q.width > 0);
    const css = getComputedStyle(a);
    return {text: a.textContent, href: a.href, dir: css.direction, bidi: css.unicodeBidi,
        font: parseFloat(css.fontSize), lines: lines.length,
        overflow: document.documentElement.scrollWidth-document.documentElement.clientWidth,
        spill: Math.max(0, ...lines.map(q => Math.max(box.left-q.left, q.right-box.right)))};
}"""

FOCUS = """() => {
    const e = document.activeElement, css = getComputedStyle(e);
    const current = document.querySelector('.video-transcript a[aria-current="true"]');
    return {visible: e.matches('.video-transcript a:focus-visible'), active: current === e,
        width: parseFloat(css.outlineWidth), color: css.outlineColor, style: css.outlineStyle,
        currentWidth: parseFloat(getComputedStyle(current).outlineWidth),
        forced: matchMedia('(forced-colors: active)').matches};
}"""


def measure(browser, root):
    ctx = browser.new_context(viewport={"width": 320, "height": 568}, is_mobile=True,
                              has_touch=True, service_workers="block", reduced_motion="reduce")
    ctx.route("**/*", lambda route: serve_local(root, route))
    page = ctx.new_page()
    page.set_default_timeout(150000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def load(path):
        print("Checking", path, flush=True)
        page.goto(ORIGIN + path, wait_until="domcontentloaded")
        assert page.evaluate("document.styleSheets.length > 0")

    def size(w, h, font):
        page.set_viewport_size({"width": w, "height": h})
        page.evaluate("""async font => {
            document.documentElement.style.fontSize = font + 'px';
            await document.fonts.ready;
            await new Promise(requestAnimationFrame);
        }""", font)

    actions, phones, focus = {}, {}, {}
    for path in LANGUAGES:
        load(path)
        bar = page.locator(".quick-actions__bar")
        # Scroll past the search module, which may intentionally yield its region.
        page.evaluate("scrollTo({top:1200, behavior:'instant'})")
        for width, height in SIZES:
            for font in ((16, 24, 32) if width in (320, 481) else (16,)):
                size(width, height, font)
                actions[f"{path}:{width}/{font}"] = bar.evaluate(ACTIONS)
    for path in (CLINIC, "/"):
        load(path)
        number = page.locator('#dr-saeed-ghezelbash-aesthetic-clinic-facts a[href^="tel:"]')
        for width in (320, 375, 390, 768):
            for font in (16, 24, 32):
                size(width, 760, font)
                phones[f"{path}:{width}/{font}"] = number.evaluate(PHONE)
    webkit = browser.browser_type.name == "webkit"
    for mode in (("none",) if webkit else ("none", "active")):
        if not webkit:
            page.emulate_media(forced_colors=mode)
        load(VIDEO)
        size(390, 844, 16)
        transcript = page.locator("details.video-transcript")
        transcript.locator("summary").focus()
        page.keyboard.press("Enter")
        transcript.locator("a[aria-current=true]").wait_for(state="visible")
        for step, key in (("current", "Tab"), ("next", "Tab"), ("back", "Shift+Tab")):
            page.keyboard.press(key)
            focus[f"{mode}:{step}"] = page.evaluate(FOCUS)
    ctx.close()
    assert not errors, errors
    return dict(engine=browser.version, actions=actions, phones=phones, focus=focus)


def verify(metrics):
    labels = {}
    for condition, bar in metrics["actions"].items():
        assert set(bar) == {"phone", "consultation", "address"}, (condition, bar)
        for action, info in bar.items():
            key = condition.split(":")[0], action
            value = (info["text"], info["href"])
            assert all(value) and labels.setdefault(key, value) == value, (condition, action, info)
            assert info["lines"] and info["spill"] <= .5 and info["own"], (condition, action, info)
            assert info["height"] >= 44, (condition, action, info)
            if action == "consultation" and condition.endswith(":320/32"):
                assert info["painted"], (condition, action, info)
    for condition, link in metrics["phones"].items():
        assert link["dir"] == "ltr" and link["bidi"] == "isolate", (condition, link)
        assert link["spill"] <= .5 and link["lines"] > 0, (condition, link)
        assert link["overflow"] <= 1, (condition, link)
        assert link["font"] >= int(condition.rsplit("/", 1)[-1]), (condition, link)
        assert "tel:" + link["text"].replace(" ", "") == link["href"], (condition, link)
        if condition.endswith("/16"):
            assert link["lines"] == 1, (condition, link)
    focus = metrics["focus"]
    for key, state in focus.items():
        mode, step = key.split(":")
        assert state["forced"] == (mode == "active"), (key, state)
        assert state["visible"] and state["active"] == (step != "next"), (key, state)
        assert state["style"] == "solid" and state["width"] >= 3, (key, state)
        assert state["color"] == focus[mode + ":next"]["color"], (key, state)
        if step == "next":
            assert 0 < state["currentWidth"] < state["width"], (key, state)
    print("PASS", metrics["engine"], len(metrics["actions"]), "action bars,",
          len(metrics["phones"]), "clinic links,", len(focus), "keyboard focus states")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path)
    parser.add_argument("--engine", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--chromium")
    parser.add_argument("--log", type=Path)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    with sync_playwright() as pw:
        engine = getattr(pw, args.engine)
        executable = args.chromium if args.engine == "chromium" else engine.executable_path
        browser = engine.launch(executable_path=executable)
        try:
            metrics = measure(browser, args.dist.resolve())
        finally:
            browser.close()
    if args.log:
        if args.log.resolve().is_relative_to(args.dist.resolve()):
            raise ValueError("Store logs outside the site")
        args.log.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    if not args.baseline:
        verify(metrics)
