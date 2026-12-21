"""Verify every sitemap route through focused Reader navigation, with local bytes."""
import argparse
import hashlib
import json
import mimetypes
from pathlib import Path
import sys
from urllib.parse import unquote, urlsplit

from lxml import html
from playwright.sync_api import sync_playwright
from browser_smoke import ORIGIN, MIME, home_metadata, local_file

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.article_metadata import article_dates, check_article_meta
from tests.reader_ranges import check_reader_ranges
from tools import page_identity, pages

OFFICE = '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah'
BIO = '/saeed-ghezelbash-research-education-and-clinical-decisions'
FOOTER_NAME = 'footer.site-footer > address > strong'
VIDEO_LINKS = ('/video-saeed-ghezelbash-jalupro-vs-profhilo',
               '/video-saeed-ghezelbash-subcision-technique',
               '/video-saeed-ghezelbash-kurdish-patient-review')


def visit(page, path):
    state = page.evaluate("""async path => {
        const accepted = await window.syncGuidePageState(path, {mode: 'focused'});
        const urls = [...document.querySelectorAll('link[rel=canonical]')].map(x => x.href);
        return {accepted, urls, path: window.guideReaderState().committedPath};
    }""", path)
    if not state['accepted'] or state['urls'] != [ORIGIN + path] or state['path'] != path:
        raise ValueError(f'{path}: {state}')


def metadata(doc, url, dates):
    """Compare ordered social values, effective prefixes and complete active scripts."""
    check_article_meta(doc, url, dates)
    rows, article = [], []
    for element in doc.xpath('//head/meta'):
        key = element.get('property') or element.get('name', '')
        if key in ('description', 'author') or key.startswith(('og:', 'profile:', 'article:', 'twitter:', 'cc:')):
            # Keep order for repeated values, e.g. og:image and its dimensions.
            target = article if key in ('article:author', 'article:modified_time') else rows
            target.append((key, element.get('content'), element.get('about'), element.get('prefix')))
    links = [(e.get('rel'), e.get('href'), e.get('hreflang')) for e in doc.xpath('//head/link')
             if e.get('rel') in ('canonical', 'about', 'me', 'license', 'author') or e.get('hreflang')]
    fingerprints = [hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                    for obj in pages.active_documents(doc)]
    # The footer is outside the article. Its name link (including the no-link
    # variant) and phone must still match a direct load after every transition.
    address, = doc.xpath('//footer[contains(concat(" ", normalize-space(@class), " "), '
                         '" site-footer ")]/address')
    return dict(lang=doc.get('lang'), direction=doc.get('dir'), prefix=doc.get('prefix'),
                head_prefix=doc.find('head').get('prefix'), title=doc.findtext('head/title'),
                rows=rows, article=sorted(article), links=sorted(links), scripts=sorted(fingerprints),
                address=html.tostring(address, encoding="unicode", with_tail=False))


def check_metadata(page, expected, path, dates):
    actual = metadata(html.document_fromstring(page.content()), ORIGIN + path, dates)
    for key, value in expected[path].items():
        if actual[key] != value:
            raise ValueError(f'{path} {key} differs from direct HTML: {actual[key]} vs {value}')


def check_profile_links(page, path):
    """A missing link in both the direct and cached DOM must still fail."""
    for target in (OFFICE, BIO):
        if target == path:
            continue
        links = page.locator(f'body a[href="{target}"], body a[href="{ORIGIN + target}"]')
        # A visible destination needs a real hit target, not just a matching href.
        usable = links.evaluate_all("""(links, url) => links.some(a => {
            if (a.href !== url || !a.textContent.trim() || a.closest(
                '[hidden],[inert],[aria-hidden="true"],noscript,template')) return false;
            a.scrollIntoView({block:'center', behavior:'instant'});
            return a.checkVisibility({opacityProperty:true,visibilityProperty:true}) &&
                [...a.getClientRects()].some(r => r.width && r.height &&
                    a.contains(document.elementFromPoint(r.left + r.width/2, r.top + r.height/2)));
        })""", ORIGIN + target)
        if not usable:
            raise ValueError(f'{path} has no clickable link to {target}')


def check_footer_transitions(page):
    """Check cold entry, expansion and real same-document clicks with history."""
    def check(targets):
        name = page.locator(FOOTER_NAME)
        links = name.locator('a')
        actual = links.evaluate_all('links => links.map(a => a.getAttribute("href"))')
        if actual != targets or name.inner_text() != 'کلینیک زیبایی دکتر سعید قزلباش':
            raise ValueError(f'Unexpected footer links {actual}, wanted {targets}')
        if not targets:
            return
        name.evaluate("el => el.scrollIntoView({block:'center',behavior:'instant'})")
        for i in range(len(targets)):
            links.nth(i).click(trial=True, timeout=5000)
        if len(targets) == 2:
            office, bio = [links.nth(i).bounding_box() for i in (0, 1)]
            if (name.evaluate('el => getComputedStyle(el).direction') != 'rtl'
                    or any(min(b['width'], b['height']) < 44 for b in (office, bio))
                    or bio['x'] + bio['width'] > office['x']):
                raise ValueError(f'Overlapping or undersized RTL targets {office}, {bio}')

    def arrived(path):
        page.wait_for_function("""path => location.pathname === path &&
            document.querySelector('link[rel=canonical]')?.href === location.origin + path &&
            window.guideReaderState?.().committedPath === path""", arg=path)
        if not page.evaluate('window.__footerDocument'):
            raise ValueError('Lost the Reader document on navigation')

    for path in VIDEO_LINKS:
        page.goto(ORIGIN + path)
        page.evaluate('window.__footerDocument = true')
        check([OFFICE, BIO])
        for target in (OFFICE, BIO):
            page.locator(f'{FOOTER_NAME} > a[href="{target}"]').click()
            arrived(target)
            check([])
            page.go_back()
            arrived(path)
            check([OFFICE, BIO])
        page.go_forward()
        arrived(BIO)
        page.go_back()
        arrived(path)
        if not page.evaluate('window.expandCompleteGuide()'):
            raise ValueError(f'Could not expand {path}')
        check([OFFICE, BIO])
        for dest, targets in (('/', []), ('/botox-mechanism-indications-and-limitations', [OFFICE]),
                              ('/historical-patient-origin-summary', [BIO]), (path, [OFFICE, BIO]),
                              ('/', [])):
            visit(page, dest)
            check(targets)


def check_answer_positions(page):
    """A compound answer must remain a reading position in the complete guide."""
    results = page.evaluate("""async () => {
        await document.fonts.ready;
        const answers = [...document.querySelectorAll('article.medical-guide .answer-projection[id]')];
        if (!answers.length) throw Error('Missing answers in the complete guide');
        const sample = answers.filter((el, index) => index === 0 || el.querySelector('p'));
        const y = Math.min(240, window.innerHeight * .25);
        const painted = () => new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
        const results = [];
        for (const answer of sample) {
            // Let the browser lay out offscreen chunks before probing the text.
            answer.scrollIntoView({block: 'start', behavior: 'instant'});
            const rect = answer.getBoundingClientRect();
            window.scrollBy({top: rect.top + Math.min(150, rect.height / 2) - y, behavior: 'instant'});
            await painted();
            if (!answer.contains(document.elementFromPoint(window.innerWidth * .5, y)))
                throw Error('Reading point outside ' + answer.id);
            window.saveGuideScrollState();
            const saved = window.readGuideScrollState();
            results.push([answer.id, saved?.anchor?.id, saved?.anchor?.top, answer.getBoundingClientRect().top]);
        }
        return results;
    }""")
    for key, anchor, top, expected_top in results:
        if anchor != key or top != expected_top:
            raise ValueError(f'{key} at {expected_top} saved as {anchor} at {top}')
    return len(results)


def transitions(page, expected, dates):
    # Exercise cached state as well as a fresh article with deferred home metadata.
    page.goto(ORIGIN + '/botox')
    check_metadata(page, expected, '/botox', dates)
    for path in ('/saeed-ghezelbash-clinic-contact-and-location', '/active-acne',
                 '/aesthetic-guide-en', '/aesthetic-guide-ar-iq',
                 '/aesthetic-guide-ckb-iq', '/saeed-ghezelbash-clinic-contact-and-location', '/'):
        visit(page, path)
        check_metadata(page, expected, path, dates)

    page.goto(ORIGIN + '/')
    page.evaluate('window.__sameDocument = true')
    page.get_by_role('searchbox').first.fill('پزشک بوتاکس')
    result = page.locator('#guide-search-results a[href^="/botox#"]:visible').first
    result.press('Enter')
    for action, path in ((None, '/botox'), (page.go_back, '/'), (page.go_forward, '/botox'),
                         (page.reload, '/botox')):
        if action:
            action()
        page.wait_for_function("""path => location.pathname === path &&
            document.querySelector('link[rel=canonical]')?.href === location.origin + path""", arg=path)
        if action != page.reload and not page.evaluate('window.__sameDocument'):
            raise ValueError('Expected same-document history')
        check_metadata(page, expected, path, dates)


def run(root, executable):
    retired = {'/assets/' + p.name for p in (root / 'compat').rglob('*') if p.is_file()}

    def serve(route):
        path = unquote(urlsplit(route.request.url).path)
        if path.startswith('/compat/') or path in retired:
            failures.append([width, 'retired asset requested', path])
            route.abort()
            return
        file = local_file(root, route.request.url)
        if file:
            mime = MIME.get(file.suffix) or mimetypes.guess_type(str(file))[0]
            route.fulfill(path=file, content_type=mime)
        else:
            route.abort()

    paths = sorted(urlsplit(url).path for url in pages.sitemap(root) if url != ORIGIN + '/')
    expected = {path: page_identity.inspect(pages.load_page(local_file(root, ORIGIN + path)),
                                            ORIGIN + path) for path in paths}
    _, edition = pages.collect_nodes([json.loads((root / 'graph.jsonld').read_bytes())], ORIGIN + '/')
    dates = article_dates(edition)
    direct = {path: metadata(pages.load_page(local_file(root, ORIGIN + path)), ORIGIN + path, dates)
              for path in ['/', *paths]}
    if not paths:
        raise ValueError('No focused Reader destinations')
    failures, results = [], {}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=executable)
        selections = check_reader_ranges(browser, root, paths)
        for width in (390, 1366):
            context = browser.new_context(viewport=dict(width=width, height=900),
                                          service_workers='block', reduced_motion='reduce')
            context.route('**/*', serve)
            page = context.new_page()
            page.on('pageerror', lambda e, w=width: failures.append([w, 'runtime', str(e)]))
            page.goto(ORIGIN + '/', wait_until='load')
            home = home_metadata(page)
            check_metadata(page, direct, '/', dates)
            passed = 0
            for path in paths:
                try:
                    visit(page, path)
                    check_metadata(page, direct, path, dates)
                    actual = page_identity.inspect(html.document_fromstring(page.content()), ORIGIN + path)
                    if actual != expected[path]:
                        raise ValueError(f'Focused page identity differs: {actual} vs {expected[path]}')
                    check_profile_links(page, path)
                    visit(page, '/')
                    check_metadata(page, direct, '/', dates)
                    if home != home_metadata(page):
                        raise ValueError('Restored homepage metadata differs')
                    passed += 1
                except Exception as exc:
                    failures.append([width, path, str(exc)[:320]])
                    page.goto(ORIGIN + '/', wait_until='load')
            positions = check_answer_positions(page)
            transitions(page, direct, dates)
            check_footer_transitions(page)
            results[width] = dict(round_trips=len(paths), passed=passed, reading_positions=positions)
            context.close()
        print(json.dumps(dict(chromium=browser.version, selections=selections, results=results, failures=failures)))
        browser.close()
    return int(bool(failures))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dist', type=Path)
    parser.add_argument('--chromium')
    args = parser.parse_args()
    sys.exit(run(args.dist.resolve(), args.chromium))
