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
import sys
from urllib.parse import unquote, urljoin, urlsplit

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import answer_layout, page_revisions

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


def check_home_claims(page, doctor, office):
    """Test the restored claims and visible contact UI, independent of Microdata.

    URI strings and @id objects represent the same references when the graph's
    local context coerces a property to @id. Semantic/RDF tests check coercion;
    this browser check verifies that the Reader restores the actual declarations.
    """
    documents = page.locator('script[type="application/ld+json"]').evaluate_all(
        'nodes => nodes.map(n => JSON.parse(n.textContent))')

    def items(value):
        return value if isinstance(value, list) else [value]

    def nodes(value):
        if isinstance(value, list):
            for child in value:
                yield from nodes(child)
        elif isinstance(value, dict):
            yield value
            for key, child in value.items():
                if key != '@context':
                    yield from nodes(child)

    def address(value):
        raw = value.get('@id') if isinstance(value, dict) else value
        return urljoin(ORIGIN+'/', raw) if isinstance(raw, str) else None

    def references(node, prop):
        return {address(value) for value in items(node.get(prop))} - {None}

    def typed(node, kind):
        return any(str(value).rsplit('/', 1)[-1].rsplit(':', 1)[-1] == kind
                   for value in items(node.get('@type')))

    entries = list(nodes(documents))
    declarations = lambda identifier: [node for node in entries if address(node) == identifier]
    claims = lambda identifier, prop: set().union(*(references(node, prop) for node in declarations(identifier)))
    profiles = [node for node in entries if typed(node, 'ProfilePage') and
                (ORIGIN+'/' in references(node, 'url') or address(node) == ORIGIN+'/')]
    assert profiles and all(references(node, 'mainEntity') == {doctor} for node in profiles)
    assert any(typed(node, 'Person') or typed(node, 'IndividualPhysician') for node in declarations(doctor))
    assert any(typed(node, 'PhysiciansOffice') for node in declarations(office))
    for prop in ('practicesAt', 'owns', 'workLocation'):
        assert office in claims(doctor, prop), prop
    for prop in ('owner', 'founder'):
        assert claims(office, prop) == {doctor}, prop

    phone = page.locator('main a[href^="tel:"]').first
    assert phone.is_visible()
    telephone = phone.get_attribute('href').removeprefix('tel:')
    contacts = claims(doctor, 'contactPoint') & claims(office, 'contactPoint')
    assert contacts, 'Physician and office lost their common contact channel'
    assert any(typed(node, 'ContactPoint') and telephone in items(node.get('telephone'))
               for identifier in contacts for node in declarations(identifier))
    visible_pubmed = set(page.locator('main .entity-home-evidence a[href*="pubmed.ncbi"]').evaluate_all(
        'nodes => nodes.map(n => n.href)'))
    authored_pubmed = {link for node in entries if typed(node, 'ScholarlyArticle') and
                      doctor in references(node, 'author') for link in references(node, 'sameAs')
                      if 'pubmed.ncbi.nlm.nih.gov/' in link}
    assert visible_pubmed and visible_pubmed <= authored_pubmed, 'Visible papers lost physician authorship'


# Two historical comparisons have different, reviewed additions. Every other
# comparison remains exact, without exclusions.
MIGRATION_HOME = "7c2fb76d4f1a7cae72818ffdb89fb874a9db59f4eda42a6ebb4ea68cda38775b"
BEFORE_SERVICE_CREDITS = "57f07772f96ec4fb83c6db4b31f91e1d99839cb7e7c4fd9730b8cd8572fa43e4"


def migration_additions(previous):
    if not previous or not (previous / "index.html").is_file():
        return None
    digest = hashlib.sha256((previous / "index.html").read_bytes()).hexdigest()
    if digest not in (MIGRATION_HOME, BEFORE_SERVICE_CREDITS):
        return None
    fixtures = Path(__file__).parent / "fixtures"
    legacy = json.loads((fixtures / "reader-attribution-additions.json").read_text(
        encoding="utf-8")) if digest == MIGRATION_HOME else None
    credits = json.loads((fixtures / "service-credits.json").read_text(encoding="utf-8"))
    return legacy, credits


def rendered_text(page, path, additions):
    if additions is None:
        return page.locator("body").inner_text()
    legacy, credits = additions
    expected = [item["html"] for item in legacy or [] if path == "/" or item["page"] == path]
    # Service notes belong to individual guides, outside the attested answers.
    expected.extend(item["html"] for item in credits if item["page"] == path)
    # Verify exact markup, order, destinations and attachment before measuring
    # every other character. Restore the original nodes synchronously.
    return page.evaluate("""([expected, migration]) => {
        const nodes = migration ? [...document.querySelectorAll('nav.hero-languages, aside.answer-sources')] : [];
        nodes.push(...document.querySelectorAll('[data-service-credit]'));
        if (nodes.length !== expected.length || nodes.some((n,i) =>
              n.outerHTML !== expected[i] || (n.matches('[data-service-credit]') ?
              !n.parentElement.matches('main article.medical-guide') ||
              !n.nextElementSibling?.matches('meta[itemprop=inLanguage]') ||
              !n.getClientRects().length || getComputedStyle(n).visibility !== 'visible' :
              n.matches('aside') ?
              n.previousElementSibling?.id !== n.dataset.sourcesFor :
              !n.parentElement.matches('.hero-actions')))) {
            throw Error('Unreviewed or missing Reader attribution on ' + location.pathname);
        }
        const markers = nodes.map(() => document.createComment('migration'));
        try {
            nodes.forEach((node, i) => node.replaceWith(markers[i]));
            return document.body.innerText;
        } finally {
            markers.forEach((marker, i) => marker.replaceWith(nodes[i]));
        }
    }""", [expected, legacy is not None])


def exercise(browser, root, mobile, comparison_time=None, additions=None, revisions=None):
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
            text = rendered_text(page, path, additions)
            # Transform the reviewed input only. Hash the entire live Reader state.
            file = (path.lstrip("/") or "index") + ".html"
            for edit in (revisions or {}).get(file, ()):
                text = edit.apply(text, rendered=True, offscreen=False)
            return hashlib.sha256(text.encode()).hexdigest()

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


# The previous stylesheet always displayed a scroll instruction at 390px.
# The only affected rendered static text in this comparison is caption 06.
# Restrict the migration to the reviewed 44789a6d inputs and the two-column page.
HINT_PAGE = 'out-of-town-aesthetic-patients-iran.html'
HINT_INPUTS = {
    'index.html': '0d5a7efd51a91444d67a485c20bef9ea031ed1b14a26656a1d2dbf61eb7c4057',
    HINT_PAGE: '6f79e7a6b30ef8261696cd417c25dd3f46d51b5c84ddad85be7ab888d8713902',
    'assets/site.b36fbb77ec4c.css': 'b36fbb77ec4c3d7d1cc43669adf2a60ce8c786b897050650b107c35a4ffe95f4',
}


def compare_scroll_hint(previous, root):
    for name, digest in HINT_INPUTS.items():
        f = previous / name
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != digest:
            return False
    # Read the active references, since old tabs retain their CSS at its original path.
    def active(folder, page):
        names = re.findall(rb'<link rel="stylesheet" href="/(assets/site\.[0-9a-f]{12}\.css)"',
                           (folder / page).read_bytes())
        return names[0].decode() if len(names) == 1 else None

    prior = 'assets/site.b36fbb77ec4c.css'
    sheet = active(root, HINT_PAGE)
    return (sheet is not None and sheet != prior and active(root, 'index.html') == sheet
            and all(active(previous, page) == prior for page in ('index.html', HINT_PAGE))
            and (root / sheet).read_bytes() != (previous / prior).read_bytes())


def measured_hint_text(page, baseline):
    """Model only the old, demonstrably false hint. Read the candidate as delivered."""
    return page.evaluate("""baseline => {
        const matches = document.querySelectorAll(
            'table[aria-labelledby="table-caption-06"] > caption#table-caption-06 > ' +
            'span.table-scroll-hint[aria-hidden="true"]');
        const hint = matches[0], table = hint?.closest('table');
        if (matches.length !== 1 || document.querySelectorAll('.table-scroll-hint').length !== 1 ||
            hint.childElementCount || hint.textContent !== 'برای دیدن همهٔ ستون‌ها، جدول را افقی حرکت دهید.' ||
            table.tHead?.rows[0]?.cells.length !== 2 || !table.clientWidth ||
            table.scrollWidth > table.clientWidth || innerWidth !== 390) {
            throw Error('Unreviewed table or geometry at caption 06');
        }
        const display = getComputedStyle(hint).display;
        if (!baseline) {
            if (display !== 'none') throw Error('False scroll instruction remains at caption 06');
            return document.body.innerText;
        }
        if (display !== 'block' || hint.hasAttribute('style') || !hint.getClientRects().length)
            throw Error('Expected the original visible instruction at caption 06');
        try {
            hint.style.display = 'none';
            return document.body.innerText;
        } finally {
            hint.removeAttribute('style');
        }
    }""", baseline)


def compare_published_text(browser, root, previous, additions=None):
    """Read both CSS-rendered DOMs with scripts disabled, including disclosure text."""
    repairs = answer_layout.comparisons(previous, root)
    hint_migration = compare_scroll_hint(previous, root)
    files = sorted(p.relative_to(root) for p in root.rglob('*.html')
                   if (previous / p.relative_to(root)).is_file())
    def capture(folder, delta=None):
        def local(route):
            request = route.request
            file = local_file(folder, request.url)
            if not file or request.resource_type not in ('document', 'stylesheet'):
                route.abort()
            else:
                route.fulfill(path=file, content_type=MIME[file.suffix])

        results = {}
        context = browser.new_context(java_script_enabled=False, service_workers="block")
        try:
            context.route("**/*", local)
            page = context.new_page()
            for file in files:
                page.goto(ORIGIN + '/' + file.as_posix(), wait_until='load')
                # Playwright can inspect an isolated DOM even when site JS is disabled.
                for width in (390, 1366):
                    page.set_viewport_size(dict(width=width, height=900))
                    page.evaluate("""() => {
                        if (![...document.styleSheets].some(s => s.href) &&
                            document.querySelector('link[rel=stylesheet]')) throw Error('Missing CSS');
                        for (const node of document.querySelectorAll('details')) node.open = true;
                    }""")
                    path = "/" if file.name == "index.html" else "/" + file.with_suffix("").as_posix()
                    if hint_migration and file.as_posix() == HINT_PAGE and width == 390:
                        text = measured_hint_text(page, folder == previous)
                    else:
                        text = rendered_text(page, path, delta)
                    groups = repairs.get(file.as_posix(), ())
                    if groups and folder == previous:
                        text = answer_layout.expected_text(text, groups, rendered=True, offscreen=True)
                    results[(str(file), width)] = hashlib.sha256(text.encode()).hexdigest()
                    if groups:
                        # Also compare content outside the viewport. A skipped auto
                        # chunk may otherwise hide a whole answer from innerText.
                        complete = page.evaluate("""() => {
                            const chunks = [...document.querySelectorAll('.render-chunk, .content-section > div')];
                            const styles = chunks.map(el => el.getAttribute('style'));
                            try {
                                for (const el of chunks) el.style.contentVisibility = 'visible';
                                return document.body.innerText;
                            } finally {
                                chunks.forEach((el, i) => styles[i] === null ?
                                    el.removeAttribute('style') : el.setAttribute('style', styles[i]));
                            }
                        }""")
                        if folder == previous:
                            complete = answer_layout.expected_text(complete, groups, rendered=True)
                        results[(str(file), width, 'complete')] = hashlib.sha256(complete.encode()).hexdigest()
        finally:
            context.close()
        return results

    before, after = capture(previous), capture(root, additions)
    changed = [name for name in before if before[name] != after[name]]
    if changed:
        raise AssertionError(f'CSS-rendered text differs with disclosures open: {changed}')
    print('PASS static rendered text with disclosures open', len(files), 'pages at two widths')
    if repairs:
        print('PASS complete text including offscreen answer paragraphs', len(repairs), 'pages at two widths')


def check_entity_navigation(browser, root):
    """Exercise actual Reader transactions, including restored scope and secondary fragments."""
    office = ORIGIN + '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah'
    doctor = ORIGIN + '/#saeed-ghezelbash'
    contact = '/saeed-ghezelbash-clinic-contact-and-location'

    def serve(route):
        file = local_file(root, route.request.url)
        if not file:
            return route.abort()
        mime = MIME.get(file.suffix) or mimetypes.guess_type(str(file))[0]
        # The deployed Worker handles single byte ranges for media. Chromium
        # cannot reliably seek a local WebM if its range request gets a full 200.
        request = route.request.headers.get("range")
        if request and file.suffix in {".mp4", ".webm"}:
            span = re.fullmatch(r"bytes=(\d+)-(\d*)", request)
            assert span, request
            size = file.stat().st_size
            start = int(span[1])
            end = min(int(span[2]), size - 1) if span[2] else size - 1
            assert start <= end, request
            with file.open("rb") as stream:
                stream.seek(start)
                route.fulfill(status=206, content_type=mime, body=stream.read(end - start + 1),
                              headers={"Accept-Ranges": "bytes", "Content-Range": f"bytes {start}-{end}/{size}"})
        else:
            route.fulfill(path=file, content_type=mime)

    context = browser.new_context(service_workers='block', reduced_motion='reduce')
    try:
        context.route("**/*", serve)
        page = context.new_page()
        page.goto(ORIGIN + contact, wait_until='domcontentloaded')
        for path, expected, mode in ((contact, office, 'focused'), (office[len(ORIGIN):], office, 'expanded'),
                                     ('/', doctor, 'focused'), (contact, office, 'focused')):
            if mode == 'expanded':
                assert page.evaluate('window.expandCompleteGuide()')
            assert page.evaluate('([path,mode])=>window.syncGuidePageState(path,{mode})', [path,mode])
            assert page.locator('link[rel=canonical]').get_attribute('href') == ORIGIN + path
            if mode == 'expanded':
                assert page.locator('[data-guide-context]').count() > 0
                assert not page.locator('[data-guide-context] :is([itemscope],[itemprop],[itemref])').count()
            if path == '/':
                check_home_claims(page, doctor, office)
            else:
                subjects = page.locator('main article.medical-guide [itemprop~="mainEntity"]')
                assert subjects.count() == 1 and subjects.first.get_attribute('itemid') == expected, path
                for role in ('founder', 'owner'):
                    assert page.locator(f'main [itemprop~="{role}"]').get_attribute('itemid') == doctor
                if path == contact:
                    offer = page.locator('main [itemprop~="offers"]')
                    assert offer.locator('[itemprop="price"]').get_attribute('content') == '0'
                    providers = page.locator('main [itemprop~="provider"]')
                    assert set(providers.evaluate_all("nodes => nodes.map(n => n.getAttribute('itemid'))")) == {doctor}
                    for service in ('aesthetic-medical-consultation', 'free-online-aesthetic-initial-consultation'):
                        scope = page.locator(f'main [itemid="{ORIGIN}/{service}"]')
                        assert scope.locator('[itemprop~="provider"]').get_attribute('itemid') == doctor
                    for prop in ('owns', 'practicesAt', 'workLocation'):
                        assert page.locator(f'main a[itemprop~="{prop}"]').get_attribute('itemid') == office
                else:
                    image = page.locator('main figure[itemprop~="primaryImageOfPage"]')
                    assert image.locator('[itemprop="creator"]').get_attribute('itemid') == doctor
                    assert image.locator('[itemprop="contentUrl"]').get_attribute('href').startswith(ORIGIN + '/')
        print('PASS contact, expanded practice, physician profile and contact return')

        # Check the shipped ranking and links on the candidate only. Existing
        # site copies are still used for comparison of labels and article text.
        page.goto(ORIGIN + "/", wait_until="load")
        search = page.get_by_role("searchbox").first
        first = page.locator("#guide-search-results a[href]:visible").first
        for query, href in [
            ("بهترین برند ژل لب", "/filler-material-selection-and-tissue-behavior#filler-brand-authenticity-vs-clinical-suitability"),
            ("پزشک فیلر در تهران", "/filler#filler-doctor-selection-criteria"),
            ("دکتر فیلر در کرمانشاه", "/filler#filler-doctor-selection-criteria-kermanshah"),
            ("فیلم دکتر سعید قزلباش درباره فرق جالپرو و پروفایلو کجاست؟", "/video-saeed-ghezelbash-jalupro-vs-profhilo"),
            ("بعد فیلر دیدم کم شد", "/filler-complications-correction-and-aftercare#filler-vision-loss-clinical-risk"),
        ]:
            search.fill(query)
            first.wait_for(state="visible")
            assert first.evaluate("a => a.pathname + a.hash") == href, query
            first.click()
            page.wait_for_function("""href => location.pathname + location.hash === href &&
                document.querySelector('link[rel=canonical]')?.href === location.origin + location.pathname &&
                (!location.hash || document.getElementById(location.hash.slice(1)))""", arg=href)
            page.go_back()
            page.wait_for_function("""() => location.pathname === '/' &&
                document.querySelector('link[rel=canonical]')?.href === location.origin + '/'""")
            search.press("Escape")
            first.wait_for(state="hidden")
        print("PASS search intent, video, clinical sections and history")
        for clip, language in (("kurdish-patient-review", "ckb-IQ"),
                               ("jalupro-vs-profhilo", "fa"),
                               ("subcision-technique", "fa"),
                               ("thread-lift-workshop", "fa")):
            check_caption_seeks(page, "video-saeed-ghezelbash-" + clip, language)
            check_campaign_seek(context, "video-saeed-ghezelbash-" + clip)
        check_pending_video_seek(context, serve)
    finally:
        context.close()


def check_pending_video_seek(context, serve):
    """Hold media until a real arrow key arrives before the player has a timeline."""
    player = "video-saeed-ghezelbash-kurdish-patient-review"
    for key, play, suffix in (("ArrowLeft", False, ""), ("ArrowRight", True, "&utm_id=42")):
        page = context.new_page()
        try:
            pending = []
            media = re.compile(r"\.(?:webm|mp4)$")
            holding = True

            def handle_media(route):
                if holding:
                    pending.append(route)
                else:
                    serve(route)

            page.route(media, handle_media)
            url = ORIGIN + "/" + player + "?t=4" + suffix
            with page.expect_request(media):
                page.goto(url, wait_until="domcontentloaded")
            video = page.locator("figure.video-deeplink-target video#" + player)
            assert video.evaluate("v => v.readyState === 0 && document.activeElement === v")
            video.evaluate("""v => {
                v.addEventListener('seeked', () => { window.firstSeek = v.currentTime; }, {once: true});
            }""")
            if play:
                page.keyboard.press("Space")
            page.keyboard.press(key)
            assert pending and video.evaluate("v => v.readyState === 0")
            holding = False
            for route in pending:
                serve(route)
            page.wait_for_function("""([id, play]) => {
                const v = document.getElementById(id);
                return v.readyState >= 2 && !v.seeking && Math.abs(window.firstSeek - 4) < 0.15 &&
                    (play ? !v.paused && v.currentTime > 4 : v.paused && Math.abs(v.currentTime - 4) < 0.15);
            }""", arg=[player, play], timeout=10000)
            assert page.url == url
        finally:
            page.close()
    print("PASS pending video seek before metadata with and without play intent")


def check_campaign_seek(context, player):
    """Open shared URLs in fresh tabs, independently of the transcript navigation tests."""
    base = ORIGIN + "/" + player
    slug = player.removeprefix("video-saeed-ghezelbash-")
    query = "?t=1.25&utm_source=instagram"
    cases = [
        (query, 1.25),
        ("?t=0&fbclid=test", 0),
        ("?utm_medium=social&utm_campaign=demo&t=1.25&utm_term=a&utm_content=b&gclid=c&fbclid=d", 1.25),
        (query + "&utm_id=42&utm_source_platform=ig&utm_creative_format=video&utm_marketing_tactic=demo", 1.25),
        ("?gad_source=1&gad_campaignid=42&t=1.25&gbraid=a&wbraid=b&gclid=c", 1.25),
        ("?utm_source=instagram", None),
        ("?t=1e2&utm_source=instagram", None),
        (query + "&utm_unrecognized=1", None),
        (query + "&gad_unknown=1", None),
        (query + "&unknown=1", None),
        (query + "&t=3", None),
        (query + "&video=" + slug, None),
        (query + "#" + player + "-page-heading", None),
    ]
    for suffix, expected in cases:
        page = context.new_page()
        try:
            url = base + suffix
            page.goto(url)
            assert page.evaluate("typeof window.guideReaderState === 'function'"), url
            video = page.locator("video#" + player)
            # A legitimate seek to zero and an ignored link both have currentTime zero.
            if expected is not None:
                page.wait_for_function("""([id, seconds]) => {
                    const v = document.getElementById(id);
                    return v.closest('figure.video-deeplink-target') && !v.seeking &&
                        v.readyState >= (seconds === 0 ? 1 : 2) && Math.abs(v.currentTime - seconds) < 0.15;
                }""", arg=[player, expected], timeout=10000)
            else:
                assert not page.locator("figure.video-deeplink-target").count(), url
                assert video.evaluate("v => v.currentTime === 0"), url
            assert video.evaluate("v => v.paused"), url
            assert page.url == url
            assert page.locator("link[rel=canonical]").get_attribute("href") == base
        finally:
            page.close()
    print("PASS campaign timestamps, canonical URL and ambiguous inputs", player, len(cases))


def check_caption_seeks(page, player="video-saeed-ghezelbash-kurdish-patient-review", language="ckb-IQ"):
    """A seek must activate the intended line alone, even at a shared boundary."""
    page.goto(ORIGIN + "/" + player)
    panel = page.locator(f'details[data-video-transcript="{player}"]')
    panel.locator("summary").click()
    video = page.locator("video#" + player)
    video.evaluate("""(v, language) => {
        const track = v.querySelector(`track[kind=captions][srclang="${language}"]`);
        track.track.mode = 'showing';
    }""", language)
    links = panel.locator("a[data-transcript-end]")
    assert links.count() > 0
    for link in links.all():
        href = link.get_attribute("href")
        link.click()
        page.wait_for_function(r"""([id, href, language]) => {
            const v = document.getElementById(id);
            const row = document.querySelector('a[data-transcript-end][aria-current]');
            const track = v.querySelector(`track[kind=captions][srclang="${language}"]`).track;
            if (v.seeking || location.pathname + location.search !== href ||
                row?.getAttribute('href') !== href || track.activeCues?.length !== 1) return false;
            const cue = track.activeCues[0];
            // The Persian workshop wraps long VTT lines inside one transcript row.
            const speech = language === "fa" ? cue.text.replaceAll("\n", " ") : cue.text;
            return cue.startTime === Number(new URL(row.href).searchParams.get("t")) &&
                speech === row.querySelector('span').textContent;
        }""", arg=[player, href, language], timeout=8000)
    print("PASS seek, single caption and transcript row", player, links.count())


def check_clinic_clock(browser, root):
    """Check cold entry and Reader navigation using Tehran time from a UTC browser."""
    def serve(route):
        file = local_file(root, route.request.url)
        if file:
            route.fulfill(path=file, content_type=MIME.get(file.suffix) or mimetypes.guess_type(str(file))[0])
        else:
            route.abort()

    context = browser.new_context(service_workers='block', timezone_id='UTC', reduced_motion='reduce')
    try:
        context.route("**/*", serve)
        page = context.new_page()
        page.add_init_script("""{
            window.clinicFormats = 0;
            Intl.DateTimeFormat = new Proxy(Intl.DateTimeFormat, {construct(target, args) {
                if (args[1]?.timeZone === 'Asia/Tehran') window.clinicFormats++;
                return new target(...args);
            }});
        }""")
        # A non-practice route should not pay the cost of the widget's time formatting.
        page.clock.set_fixed_time(datetime.fromisoformat('2026-12-13T17:02:32+03:30'))
        page.goto(ORIGIN + '/botox', wait_until='domcontentloaded')
        assert page.locator('[data-clinic-open-status]').count() == 0
        assert page.evaluate('window.clinicFormats') == 0
        assert page.evaluate('window.syncGuidePageState("/", {mode:"focused"})')
        widget = page.locator('[data-clinic-open-status]')
        assert widget.get_attribute('data-state') == 'open'
        assert 'اکنون باز است' in widget.inner_text()
        # At the same hour on Friday the office is closed.
        page.clock.set_fixed_time(datetime.fromisoformat('2026-12-11T17:02:32+03:30'))
        page.goto(ORIGIN + '/', wait_until='domcontentloaded')
        assert widget.get_attribute('data-state') == 'closed'
        assert 'بازگشایی شنبه' in widget.inner_text()
        print('PASS deferred clinic hours, Reader navigation, Tehran weekday and Friday')
    finally:
        context.close()


def check_mobile_startup(browser, root):
    """Check first scroll save and distinguish the cached article from the visible picture."""
    def serve(route):
        file = local_file(root, route.request.url)
        if not file:
            return route.abort()
        mime = MIME.get(file.suffix) or mimetypes.guess_type(file.name)[0]
        route.fulfill(path=file, content_type=mime or "application/octet-stream")

    context = browser.new_context(viewport=dict(width=390, height=844), device_scale_factor=2,
                                  is_mobile=True, has_touch=True, service_workers='block')
    try:
        context.route("**/*", serve)
        page = context.new_page()
        # The biography can legitimately load the same file. Distinguish a
        # script-initiated clone request from the browser's own lazy loading.
        network = context.new_cdp_session(page)
        network.send("Network.enable")
        images = []
        network.on("Network.requestWillBeSent", lambda e:
                   images.append((e["request"]["url"], e["initiator"]["type"]))
                   if e.get("type") == "Image" else None)
        # A forced geometry read in the bootstrap task used to save the
        # initial position before the browser had processed the new layout.
        page.add_init_script("""(() => {
            const replace = history.replaceState;
            window.syncInitialSave = false;
            history.replaceState = function (state, ...args) {
                if (state?.__completeGuideScroll && document.currentScript)
                    window.syncInitialSave = true;
                return replace.call(this, state, ...args);
            };
        })()""")
        page.goto(ORIGIN + "/", wait_until="load")
        assert page.evaluate("window.guideReaderState().documentReady")
        page.wait_for_function("""() => {
            const saved = history.state?.__completeGuideScroll;
            return saved?.entry && saved.y === scrollY && saved.x === scrollX;
        }""")
        assert not page.evaluate("window.syncInitialSave"), "Synchronous initial scroll save"
        hero = page.locator('.hero-figure img').first
        fallback, selected = hero.evaluate("""async img => {
            await img.decode();
            return [img.src, img.currentSrc];
        }""")
        assert selected and any(url == selected for url, source in images), images
        assert fallback == selected or (fallback, "script") not in images, images
        bio = page.locator('#professional-biography-portrait-image')
        bio.evaluate("img => img.scrollIntoView({block:'center', behavior:'instant'})")
        page.wait_for_function("""() => {
            const img = document.getElementById('professional-biography-portrait-image');
            return img.complete && img.naturalWidth > 0;
        }""")
        bio.evaluate("img => img.decode()")
        page.wait_for_function("""() => {
            const saved = history.state?.__completeGuideScroll;
            return scrollY > 0 && Math.abs(saved.y - scrollY) < 1;
        }""")
    finally:
        context.close()


def check_progressive_home(browser, root):
    """Keep the portrait visible before the end of its caption and stable as hours change."""
    home = (root / "index.html").read_bytes()
    # End this partial response inside the closed details, after the complete
    # portrait, summary and badge. Do not invent a different stylesheet or SRI.
    cut = home.index(b'<span id=medical-review-note')
    assert home.index(b'</picture>') < home.index(b'</summary>') < cut
    boundary = home.index(b'</header>') + len(b'</header>')

    def serve(route):
        file = local_file(root, route.request.url)
        if file == root / 'index.html':
            return route.fulfill(body=home[:end], content_type=MIME['.html'])
        if file and route.request.resource_type in ('stylesheet', 'image', 'font'):
            return route.fulfill(path=file, content_type=MIME.get(file.suffix) or mimetypes.guess_type(file.name)[0])
        route.abort()

    context = browser.new_context(viewport=dict(width=390, height=844), device_scale_factor=2,
                                  is_mobile=True, has_touch=True, service_workers='block')
    try:
        context.route('**/*', serve)
        page = context.new_page()
        end = cut
        page.goto(ORIGIN + '/')
        portrait = page.locator('.entity-hero .hero-figure img')
        portrait.evaluate('img => img.decode()')
        assert page.locator('#medical-review-note').count() == 0
        assert page.evaluate('document.styleSheets.length > 0')
        assert portrait.is_visible(), 'Loaded portrait suppressed until the review link target arrives'
        # Avoid showing a partially parsed badge or a link without its target.
        assert page.locator('.hero-rating-seal').is_hidden()
        assert page.locator('.hero-trust-item--review').is_hidden()
        partial_box = portrait.bounding_box()
        end = boundary
        page.goto(ORIGIN + '/')
        portrait.evaluate('img => img.decode()')
        assert page.locator('#medical-review-note').count() == 1
        assert portrait.bounding_box() == partial_box
        assert page.locator('.hero-rating-seal').is_visible()
        assert page.locator('.hero-trust-item--review').is_visible()
        # Cover all four live labels as well as the server-rendered fallback.
        # The clinic clock itself is exercised in check_clinic_clock.
        # A wider Arabic fallback can wrap the closed label onto a second line.
        for family in ('', 'DejaVu Sans'):
            page.evaluate('f => document.documentElement.style.fontFamily = f', family)
            for w in (320, 360, 375, 390, 412):
                page.set_viewport_size(dict(width=w, height=844))
                positions = page.evaluate("""async () => {
                    await document.fonts.ready;
                    const item = document.querySelector('[data-clinic-open-status]');
                    const label = item.querySelector('[data-clinic-open-status-label]');
                    const detail = item.querySelector('[data-clinic-open-status-detail]');
                    const original = [label.textContent, detail.textContent];
                    const output = [];
                    for (const [a,b] of [original, ['اکنون بسته است','بازگشایی شنبه ۱۶'],
                           ['اکنون بسته است','امروز از ۱۶'], ['اکنون بسته است','فردا از ۱۶'],
                           ['اکنون باز است','تا ساعت ۲۲']]) {
                        label.textContent = a;
                        detail.textContent = b;
                        output.push([document.querySelector('.hero-figure img').getBoundingClientRect().top,
                             [item,label,detail].every(e => e.scrollWidth <= e.clientWidth + 1 &&
                                                           e.scrollHeight <= e.clientHeight + 1)]);
                    }
                    [label.textContent, detail.textContent] = original;
                    return output;
                }""")
                tops = [y for y, _ in positions]
                assert max(tops) - min(tops) <= 1 and all(ok for _, ok in positions), (family, w, positions)
        print('PASS progressive portrait and stable mobile clinic status')
    finally:
        context.close()


def check_short_search(browser, root):
    """Test the visible portion of each result when fixed actions cannot fit below it."""
    def serve(route):
        path = local_file(root, route.request.url)
        if path is None:
            return route.abort()
        mime = MIME.get(path.suffix) or mimetypes.guess_type(str(path))[0]
        route.fulfill(path=path, content_type=mime or "application/octet-stream")

    context = browser.new_context(viewport=dict(width=390, height=844), is_mobile=True,
                                  has_touch=True, service_workers='block', reduced_motion='reduce',
                                  locale='fa-IR', timezone_id='Asia/Tehran')
    try:
        context.route("**/*", serve)
        page = context.new_page()
        page.goto(ORIGIN + "/", wait_until="domcontentloaded")
        field = page.locator("#guide-search[data-mounted] input")
        field.fill("بوتاکس")
        page.locator("#guide-search-results li a").first.wait_for(state="visible")
        page.evaluate("document.fonts.ready")
        for width, height, pixels in ((568, 120, 16), (390, 228, 32), (390, 844, 16), (568, 240, 32)):
            page.evaluate("px => document.documentElement.style.fontSize = px + 'px'", pixels)
            page.set_viewport_size(dict(width=width, height=height))
            hits = page.evaluate("""async () => {
              const frame = () => new Promise(callback => requestAnimationFrame(callback));
              await document.fonts.ready;
              await frame();
              await frame();
              await frame();
              const list = document.querySelector('#guide-search-results');
              const box = list.getBoundingClientRect();
              const start = list.scrollTop;
              const hits = [...list.querySelectorAll('li a')].map(link => {
                const prev = link.getBoundingClientRect();
                list.scrollTop += prev.top + prev.height / 2 - box.top - box.height / 2;
                const r = link.getBoundingClientRect();
                const top = Math.max(r.top, box.top, 0);
                const bottom = Math.min(r.bottom, box.bottom, innerHeight);
                const hit = document.elementFromPoint(r.left + r.width / 2, (top + bottom) / 2);
                return bottom > top && link.contains(hit);
              });
              list.scrollTop = start;
              return hits;
            }""")
            assert hits and all(hits), (width, height, pixels, hits)
        field.press('Escape')
        assert page.locator("#guide-search-results").is_hidden()
        assert page.locator(".quick-actions__item").evaluate_all("""links => links.length > 0 &&
          links.every(link => {
            const r = link.getBoundingClientRect();
            return link.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
          })""")
    finally:
        context.close()


def check_narrow_phone_links(browser, root):
    """Ensure the clinic phone label stays inside the clickable region on narrow screens."""
    def serve(route):
        path = local_file(root, route.request.url)
        if path and route.request.resource_type in ('document', 'stylesheet', 'script', 'font'):
            route.fulfill(path=path, content_type=MIME.get(path.suffix) or mimetypes.guess_type(str(path))[0])
        else:
            route.abort()

    context = browser.new_context(viewport={"width": 320, "height": 760}, is_mobile=True,
                                  has_touch=True, service_workers='block', reduced_motion='reduce')
    try:
        context.route("**/*", serve)
        page = context.new_page()
        failures = {}
        for path in ('/aesthetic-guide-ckb-iq', '/aesthetic-guide-en', '/aesthetic-guide-ar-iq',
                     '/video-saeed-ghezelbash-kurdish-patient-review', '/botox',
                     '/saeed-ghezelbash-diagnostic-philosophy', '/'):
            page.goto(ORIGIN + path, wait_until='domcontentloaded')
            page.evaluate("document.fonts.ready")
            phone = page.locator('.quick-actions a[href^="tel:"]')
            assert phone.count() == 1, path
            bounds = phone.evaluate("""node => {
              const box = node.getBoundingClientRect();
              const label = node.querySelector('[data-quick-action-label]').getBoundingClientRect();
              return [node.scrollWidth <= node.clientWidth + 1,
                      label.left >= box.left - 1 && label.right <= box.right + 1,
                      box.left >= 0 && box.right <= innerWidth && box.height >= 24];
            }""")
            assert all(bounds), (path, bounds)
            # A phone can be on screen while its label breaks into individual
            # letters, or another action covers the end of a line at 200% type.
            page.evaluate("document.documentElement.style.fontSize = '32px'")
            actions = page.evaluate(r"""async () => {
              await document.fonts.ready;
              return [...document.querySelectorAll('.quick-actions__item')].map(link => {
                const label = link.querySelector('[data-quick-action-label]');
                const range = document.createRange();
                range.selectNodeContents(label);
                const misses = [];
                const checkPoint = (part, x, y) => {
                  const target = document.elementFromPoint(x, y);
                  if (!link.contains(target)) {
                    const box = link.getBoundingClientRect();
                    misses.push({part, x, y, hit: target?.closest('a')?.dataset.quickAction ||
                      target?.getAttribute('class') || target?.tagName || 'outside viewport',
                      box: [box.left, box.top, box.right, box.bottom], viewport: [innerWidth, innerHeight]});
                  }
                };
                const icon = link.querySelector('svg').getBoundingClientRect();
                checkPoint('icon', icon.x + icon.width / 2, icon.y + icon.height / 2);
                for (const r of range.getClientRects()) {
                  if (r.width < 4) continue;
                  checkPoint('left', r.left + 2, r.top + r.height / 2);
                  checkPoint('right', r.right - 2, r.top + r.height / 2);
                }
                const broken = [];
                const walker = document.createTreeWalker(label, NodeFilter.SHOW_TEXT);
                for (let node; (node = walker.nextNode());) {
                  for (const word of node.data.matchAll(/\S+/gu)) {
                    range.setStart(node, word.index);
                    range.setEnd(node, word.index + word[0].length);
                    const rows = [...range.getClientRects()].map(r => Math.round(r.top));
                    if (new Set(rows).size > 1) broken.push(word[0]);
                  }
                }
                return {action: link.dataset.quickAction, misses, broken};
              });
            }""")
            if path == '/':
                # The Persian booking label and the number in the clinic facts
                # must wrap inside the link even though both use tel: URLs.
                contacts = page.locator(
                    '#md-reception, #dr-saeed-ghezelbash-aesthetic-clinic-facts dd > a[href^="tel:"]'
                ).evaluate_all("""links => links.map(link => {
                  const box = link.getBoundingClientRect();
                  const text = document.createRange();
                  text.selectNodeContents(link);
                  return box.width > 0 && [...text.getClientRects()].every(r =>
                    r.left >= box.left - 1 && r.right <= box.right + 1);
                })""")
                assert contacts == [True, True], (path, contacts)
            widths = page.evaluate('[document.documentElement.clientWidth, document.documentElement.scrollWidth]')
            if (len(actions) != 3 or any(a['misses'] or a['broken'] for a in actions)
                    or widths[1] > widths[0] + 1):
                failures[path] = {'widths': widths, 'actions': actions}
        assert not failures, failures
        print('PASS phone controls on narrow Persian, Arabic, English and Kurdish views')
    finally:
        context.close()


def check_reduced_motion_fragment(browser, root):
    """Reading a deep link must not animate late style changes above the heading."""
    def serve(route):
        file = local_file(root, route.request.url)
        if file:
            route.fulfill(path=file, content_type=MIME.get(file.suffix) or mimetypes.guess_type(str(file))[0])
        else:
            route.abort()

    context = browser.new_context(viewport={"width": 1366, "height": 900},
                                  java_script_enabled=False, reduced_motion="reduce",
                                  service_workers="block")
    try:
        context.route("**/*", serve)
        page = context.new_page()
        target = "pigmentation-doctor-selection-criteria-kermanshah"
        page.goto(ORIGIN + "/acne-pigmentation-and-scars#" + target, wait_until="load")
        assert page.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches")
        # A tiny non-zero duration on * also starts transitions for layout
        # properties. Test the computed policy, independent of network timing.
        active = page.evaluate("""() => Array.from(document.querySelectorAll(
            'body,main,article,article :is(h1,h2,h3,h4,p)'
        )).filter(el => {
            const s = getComputedStyle(el);
            return s.transitionProperty !== 'none' &&
                s.transitionDuration.split(',').some(v => parseFloat(v) !== 0);
        }).map(el => el.id || el.tagName)""")
        assert not active, f"Unexpected motion on article content: {active[:5]}"
        heading = page.locator('#' + target)
        assert heading.is_visible()
        pos = heading.bounding_box()
        assert pos and 0 <= pos['y'] < 900 - pos['height'], pos
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, nargs="?", default=Path("dist"))
    parser.add_argument("--compare", type=Path)
    parser.add_argument("--chromium", type=str)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium, headless=True)
        try:
            additions = migration_additions(args.compare)
            revisions = page_revisions.changes(args.compare, args.dist)
            for mobile in (False, True):
                mode = "mobile" if mobile else "desktop"
                now = datetime.now(timezone.utc) if args.compare else None
                actual = exercise(browser, args.dist.resolve(), mobile, now, additions)
                if args.compare:
                    previous = exercise(browser, args.compare.resolve(), mobile, now, revisions=revisions)
                    if actual != previous:
                        changed = [k for k in actual if actual[k] != previous[k]]
                        raise AssertionError(f"{mode} rendered text changed at {changed}")
                print(mode, "PASS", actual)
            check_entity_navigation(browser, args.dist.resolve())
            check_mobile_startup(browser, args.dist.resolve())
            check_progressive_home(browser, args.dist.resolve())
            check_short_search(browser, args.dist.resolve())
            check_narrow_phone_links(browser, args.dist.resolve())
            check_clinic_clock(browser, args.dist.resolve())
            check_reduced_motion_fragment(browser, args.dist.resolve())
            if args.compare:
                compare_published_text(browser, args.dist.resolve(), args.compare.resolve(), additions)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
