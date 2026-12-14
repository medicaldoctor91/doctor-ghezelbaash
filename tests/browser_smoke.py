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
from urllib.parse import unquote, urljoin, urlsplit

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


def exercise(browser, root, mobile, comparison_time=None, additions=None):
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
            return hashlib.sha256(rendered_text(page, path, additions).encode()).hexdigest()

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


def compare_published_text(browser, root, previous, additions=None):
    """Read both CSS-rendered DOMs with scripts disabled, including disclosure text."""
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
                    text = rendered_text(page, path, delta)
                    results[(str(file), width)] = hashlib.sha256(text.encode()).hexdigest()
        finally:
            context.close()
        return results

    before, after = capture(previous), capture(root, additions)
    changed = [name for name in before if before[name] != after[name]]
    if changed:
        raise AssertionError(f'CSS-rendered text differs with disclosures open: {changed}')
    print('PASS static rendered text with disclosures open', len(files), 'pages at two widths')


def check_entity_navigation(browser, root):
    """Exercise actual Reader transactions, including restored scope and secondary fragments."""
    office = ORIGIN + '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah'
    doctor = ORIGIN + '/#saeed-ghezelbash'
    contact = '/saeed-ghezelbash-clinic-contact-and-location'

    def serve(route):
        file = local_file(root, route.request.url)
        if file:
            route.fulfill(path=file, content_type=MIME.get(file.suffix) or mimetypes.guess_type(str(file))[0])
        else:
            route.abort()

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
    finally:
        context.close()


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


def check_action_links(browser, root):
    """Check the actual hit targets without auto-scrolling a covered link into view."""
    def serve(route):
        path = local_file(root, route.request.url)
        if path and route.request.resource_type in ('document', 'stylesheet', 'script', 'font', 'image'):
            route.fulfill(path=path, content_type=MIME.get(path.suffix) or mimetypes.guess_type(str(path))[0])
        else:
            route.abort()

    def settle(page):
        page.evaluate("""async () => {
          await document.fonts.ready;
          for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame);
        }""")

    def check_bar(page):
        assert page.locator('.quick-actions a[href^="tel:"]').count() == 1
        labels = page.locator('.quick-actions [data-quick-action-label]')
        assert labels.count() == 3
        failed = labels.evaluate_all("""labels => labels.filter(label => {
          const a = label.closest('a'), box = a.getBoundingClientRect(), span = label.getBoundingClientRect();
          const range = document.createRange();
          range.selectNodeContents(label);
          const r = range.getBoundingClientRect();
          return a.scrollWidth > a.clientWidth + 1 || box.left < 0 || box.right > innerWidth ||
            span.left < box.left - 1 || span.right > box.right + 1 ||
            box.height < 24 || r.left < box.left - 1 || r.right > box.right + 1 ||
            !a.contains(document.elementFromPoint(r.x + r.width/2, r.y + r.height/2));
        }).map(label => label.textContent)""")
        assert not failed, (page.url, page.viewport_size, failed)

    def check_hero(page, require_all=False):
        settle(page)
        links = page.locator('.hero-actions a[href]')
        assert page.locator('.hero-actions a[href^="tel:"]').count() == 1
        assert page.locator('.hero-languages a[hreflang]').count() == 3
        misses = links.evaluate_all("""(links, all) => links.flatMap(a => {
          const r = a.getBoundingClientRect(), x = r.x + r.width/2, y = r.y + r.height/2;
          if (!all && (y < 0 || y >= innerHeight)) return [];
          const hit = document.elementFromPoint(x, y)?.closest('a');
          return hit === a && r.height >= 24 ? [] : [[a.href, hit?.href]];
        })""", require_all)
        assert not misses, (page.viewport_size, page.evaluate('scrollY'), misses)

    for mobile, size in [(False, dict(width=1366, height=768)), (True, dict(width=320, height=760))]:
        with browser.new_context(viewport=size, is_mobile=mobile,
                                 has_touch=mobile, service_workers='block', reduced_motion='reduce') as context:
            context.route("**/*", serve)
            page = context.new_page()
            for path in ('/aesthetic-guide-ckb-iq', '/aesthetic-guide-en', '/aesthetic-guide-ar-iq',
                         '/video-saeed-ghezelbash-kurdish-patient-review', '/botox'):
                page.goto(ORIGIN + path, wait_until='domcontentloaded')
                settle(page)
                check_bar(page)
            print('PASS translated call, chat and directions labels', size)
            if not mobile:
                continue

            page.goto(ORIGIN + '/', wait_until='load')
            for width, height in [(320, 760), (375, 667), (390, 800), (390, 844), (720, 900), (768, 900)]:
                page.set_viewport_size(dict(width=width, height=height))
                page.evaluate('scrollTo(0, 0)')
                check_hero(page)
                if width == 375:
                    # Capture the native touch destination without launching a call or chat.
                    reservation = page.locator('.hero-actions a[href^="tel:"]')
                    x, y = reservation.evaluate("""a => {
                      window.addEventListener('click', event => {
                        event.preventDefault();
                        event.stopImmediatePropagation();
                        window.hitReservation = a.contains(event.target);
                      }, {capture:true, once:true});
                      const r = a.getBoundingClientRect();
                      return [r.x + r.width/2, r.y + r.height/2];
                    }""")
                    page.touchscreen.tap(x, y)
                    assert page.evaluate("window.hitReservation"), (width, height)
                if width == 390 and height == 800:
                    page.locator('.hero-action--location').focus()
                    page.keyboard.press('Tab')
                    assert page.locator('.hero-languages a:focus').count() == 1
                    check_hero(page)
                page.evaluate('scrollTo(0, 240)')
                check_hero(page, require_all=True)
                check_bar(page)
            print('PASS reservation, secondary actions and language hits across viewport changes')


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
            for mobile in (False, True):
                mode = "mobile" if mobile else "desktop"
                now = datetime.now(timezone.utc) if args.compare else None
                actual = exercise(browser, args.dist.resolve(), mobile, now, additions)
                if args.compare:
                    previous = exercise(browser, args.compare.resolve(), mobile, now)
                    if actual != previous:
                        changed = [k for k in actual if actual[k] != previous[k]]
                        raise AssertionError(f"{mode} rendered text changed at {changed}")
                print(mode, "PASS", actual)
            check_entity_navigation(browser, args.dist.resolve())
            check_action_links(browser, args.dist.resolve())
            check_clinic_clock(browser, args.dist.resolve())
            if args.compare:
                compare_published_text(browser, args.dist.resolve(), args.compare.resolve(), additions)
        finally:
            browser.close()


if __name__ == "__main__":
    main()
