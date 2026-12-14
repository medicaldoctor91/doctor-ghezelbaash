"""Verify every sitemap route through focused Reader navigation, with local bytes."""
import argparse
import json
import mimetypes
from pathlib import Path
import sys
from urllib.parse import urlsplit

from lxml import html
from playwright.sync_api import sync_playwright
from browser_smoke import ORIGIN, MIME, home_metadata, local_file

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import page_identity, pages


def visit(page, path):
    state = page.evaluate("""async path => {
        const accepted = await window.syncGuidePageState(path, {mode: 'focused'});
        const urls = [...document.querySelectorAll('link[rel=canonical]')].map(x => x.href);
        return {accepted, urls, path: window.guideReaderState().committedPath};
    }""", path)
    if not state['accepted'] or state['urls'] != [ORIGIN + path] or state['path'] != path:
        raise ValueError(f'{path}: {state}')


def run(root, executable):
    def serve(route):
        file = local_file(root, route.request.url)
        if file:
            mime = MIME.get(file.suffix) or mimetypes.guess_type(str(file))[0]
            route.fulfill(path=file, content_type=mime)
        else:
            route.abort()

    paths = sorted(urlsplit(url).path for url in pages.sitemap(root) if url != ORIGIN + '/')
    expected = {path: page_identity.inspect(pages.load_page(local_file(root, ORIGIN + path)),
                                            ORIGIN + path) for path in paths}
    if not paths:
        raise ValueError('No focused Reader destinations')
    failures, results = [], {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=executable)
        for width in (390, 1366):
            context = browser.new_context(viewport=dict(width=width, height=900),
                                          service_workers='block', reduced_motion='reduce')
            context.route('**/*', serve)
            page = context.new_page()
            page.on('pageerror', lambda e, w=width: failures.append([w, 'runtime', str(e)]))
            page.goto(ORIGIN + '/', wait_until='load')
            home = home_metadata(page)
            passed = 0
            for path in paths:
                try:
                    visit(page, path)
                    actual = page_identity.inspect(html.document_fromstring(page.content()), ORIGIN + path)
                    if actual != expected[path]:
                        raise ValueError(f'Focused page identity differs: {actual} vs {expected[path]}')
                    visit(page, '/')
                    if home != home_metadata(page):
                        raise ValueError('Restored homepage metadata differs')
                    passed += 1
                except Exception as exc:
                    failures.append([width, path, str(exc)[:320]])
                    page.goto(ORIGIN + '/', wait_until='load')
            results[width] = dict(round_trips=len(paths), passed=passed)
            context.close()
        print(json.dumps(dict(chromium=browser.version, results=results, failures=failures)))
        browser.close()
    return int(bool(failures))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dist', type=Path)
    parser.add_argument('--chromium')
    args = parser.parse_args()
    sys.exit(run(args.dist.resolve(), args.chromium))
