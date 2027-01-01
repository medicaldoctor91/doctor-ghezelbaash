"""Offline Chromium mutation checks. No files in dist are written.
python3 tests/reader_mutation.py dist
"""
import argparse
import base64
import hashlib
import json
import mimetypes
import re
from pathlib import Path
from urllib.parse import urlsplit
from lxml import html as markup
from playwright.sync_api import sync_playwright

ORIGIN = 'https://www.ghezelbaash.ir'


def active_asset(root, kind):
    # A tab open during deploy can still need a previous immutable guide.
    home = markup.fromstring((root / 'index.html').read_bytes())
    if kind == 'reader':
        path, = home.xpath('//script[starts-with(@src, "/assets/reader.")]/@src')
    else:
        meta = {'guide': 'guide-reader-resource', 'guide-search': 'guide-search-resource'}[kind]
        path, = home.xpath('//meta[@name=$meta]/@content', meta=meta)
    assert re.fullmatch(r'/assets/' + re.escape(kind) + r'\.[0-9a-f]{12}\.(js|json)', path)
    return root / path[1:]


def encode(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()

def integrity(data):
    return b'sha384-' + base64.b64encode(hashlib.sha384(data).digest())

def document(item):
    return item['document'] if 'document' in item else json.loads(item['text'])


def variant(meta, name):
    """Edit copies of the real wire data. Never synthesize a second graph for v3."""
    modern = meta['schemaVersion'] == 3
    doctor = ORIGIN+'/#saeed-ghezelbash'
    original = meta['scripts']
    if modern:
        graph = next(entry for entry in original if '@graph' in document(entry))
    else:
        graph = meta['canonicalGraph']
    graph_id = graph.get('id')
    graph['id'] = 'alternate-full-graph'
    graph_doc = document(graph)
    if modern and name in ('legacy', 'legacy-v2'):
        # Real v3 graph as legacy inert data, plus a compact active profile.
        modern = False
        meta['schemaVersion'] = 2
        meta['canonicalGraph'] = graph
        original = [{'text':encode({
            '@context':'https://schema.org', '@type':'ProfilePage',
            '@id':ORIGIN+'/webpage', 'url':ORIGIN+'/',
            'mainEntity':{'@id':doctor, '@type':'Person'}
        }).decode()}]
    for i,entry in enumerate(original):
        if entry is not graph:
            entry['id'] = f'structured-data-{i}'

    def entry(key, data):
        return {'id':key, 'document':data} if modern else {'id':key, 'text':encode(data).decode()}

    extra = entry('supplement', {'@context':'https://schema.org','@type':'WebSite','url':ORIGIN+'/'})
    meta['scripts'] = [extra, *original]
    if name in ('singleton','embedded','wrong-nested','wrong-type','wrong-base','id-only','split-profile'):
        record = graph if modern else next(e for e in original if 'ProfilePage' in e['text'])
        data = document(record)
        nodes = data.get('@graph',[data])
        def addr(v):
            return v.get('@id', v.get('@value')) if isinstance(v,dict) else v
        node = next(n for n in nodes if 'ProfilePage' in str(n.get('@type')) and
                    addr(n.get('url', n.get('@id'))) == ORIGIN+'/')
        if name == 'split-profile':
            subject = node.pop('mainEntity')
            meta['scripts'].append(entry('subject', {
                '@context':data['@context'], '@id':node['@id'], 'mainEntity':subject
            }))
        if name == 'id-only':
            node.pop('url', None)
            node['@id'] = ORIGIN+'/'
        if name == 'wrong-type':
            who = next((n for n in nodes if n.get('@id')==doctor), node['mainEntity'])
            who['@type'] = 'Organization'
        if name == 'wrong-base':
            node['@context'] = {'@base':'https://example.invalid/'}
            node['mainEntity'] = {'@id':'#saeed-ghezelbash'}
        if name in ('singleton','embedded','wrong-nested'):
            if name == 'wrong-nested':
                node['mainEntity'] = {'@id':ORIGIN+'/#unrelated'}
            if name == 'singleton':
                nodes.remove(node)
                meta['scripts'].append(entry('profile', {'@context':data['@context'],'@graph':node}))
            else:
                nodes[nodes.index(node)] = {'@type':'WebSite','mainEntity':node}
        if not modern:
            record['text'] = encode(data).decode()
    if name == 'wrong-subject':
        meta['scripts'][0] = entry('supplement', {'@context':'https://schema.org','@type':'ProfilePage',
                                   'url':ORIGIN+'/', 'mainEntity':{'@id':ORIGIN+'/#unrelated'}})
    if name == 'missing-profile':
        meta['scripts'] = [extra]
    if name == 'duplicate':
        extra['id'] = original[0]['id']
    if name == 'bad-graph':
        graph_doc['@graph'] = []
    if name == 'legacy':
        meta['schemaVersion'] = 1
        graph['text'] = encode(graph_doc).decode()
        graph.pop('document', None)
    return graph_id


def exercise(browser, root, candidate, case, observe=False):
    direct = case == 'direct' or case.startswith('direct-')
    case_name = case.removeprefix('direct-')
    old_reader = active_asset(root, 'reader')
    reader = (candidate or old_reader).read_bytes()
    guide_file = active_asset(root, 'guide')
    guide = json.loads(guide_file.read_bytes())
    meta = json.loads((root / guide['metadataPath'][1:]).read_bytes())
    original_graph_id = variant(meta, case_name)
    payload = {}
    def asset(kind, obj):
        data = encode(obj)
        name = f'/assets/{kind}.{hashlib.sha256(data).hexdigest()[:12]}.json'
        payload[name] = data
        return name
    guide['metadataPath'] = asset('guide-meta',meta)
    guide_path = asset('guide',guide)
    requests = []
    errors = []
    def serve(route):
        parts = urlsplit(route.request.url)
        if parts.netloc != 'www.ghezelbaash.ir':
            route.abort()
            return
        path = parts.path
        requests.append(path)
        if path in payload:
            route.fulfill(body=payload[path],content_type='application/json')
            return
        asset_file = (root / (path[1:] or 'index.html')).resolve()
        if not asset_file.suffix:
            asset_file = asset_file.with_suffix('.html')
        if root not in asset_file.parents or not asset_file.is_file():
            route.fulfill(status=404)
            return
        body = asset_file.read_bytes()
        mime = mimetypes.guess_type(asset_file.name)[0] or 'application/octet-stream'
        if asset_file == old_reader:
            body = reader
            mime = 'text/javascript'
        if asset_file.suffix == '.html':
            body = body.replace(integrity(old_reader.read_bytes()),integrity(reader))
            body = body.replace(('/assets/'+guide_file.name).encode(),guide_path.encode())
            if path == '/botox':
                # Unrelated graph-shaped data is neither a Reader resource nor
                # a doctor profile. It must survive metadata transactions.
                extra_state = b'<script type="application/json" id="other-data">{"@context":"https://schema.org","@graph":[{"@type":"WebSite"}]}</script>'
                body = body.replace(b'</body>', extra_state+b'</body>')
            if path == '/':
                if 'canonicalGraph' in meta:
                    body = body.replace(f'id="{original_graph_id}"'.encode(),b'id="alternate-full-graph"')
                body = re.sub(rb'<script\b[^>]*type="application/ld\+json"[^>]*>.*?</script>', b'', body, flags=re.S)
                tags = b''.join(f'<script type="application/ld+json" id="{item["id"]}">'.encode() +
                                encode(document(item)).replace(b'<',b'\\u003c') + b'</script>'
                                for item in meta['scripts'])
                body = body.replace(b'</head>',tags+b'</head>')
            mime = 'text/html; charset=utf-8'
        route.fulfill(body=body,content_type=mime)
    context = browser.new_context(service_workers='block')
    context.route('**/*',serve)
    try:
        page = context.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(ORIGIN+'/botox',wait_until='domcontentloaded')
        if not direct:
            assert page.evaluate('window.expandCompleteGuide()'), case
        success = page.evaluate('window.syncGuidePageState("/", {mode:"focused"})')
        if not direct:
            assert guide['metadataPath'] in requests, requests
        else:
            assert '/' in requests, requests
        if observe:
            print('Previous runtime accepted variant:', case, success)
            return
        assert page.locator('#other-data').count() == 1, case
        if case_name in ('missing-profile','bad-graph','duplicate','wrong-subject','wrong-nested','wrong-base','wrong-type'):
            assert not success, case
            assert page.locator('link[rel=canonical]').get_attribute('href')==ORIGIN+'/botox'
        else:
            assert success,case
            restored = page.eval_on_selector_all('head script[type="application/ld+json"]','nodes=>nodes.map(s=>[s.id,JSON.parse(s.textContent)])')
            expected = {s['id']:document(s) for s in meta['scripts']}
            assert len(restored) == len(expected) and dict(restored) == expected, case
            legacy = meta.get('canonicalGraph')
            if legacy:
                actual = page.eval_on_selector('#alternate-full-graph','s=>JSON.parse(s.textContent)')
                assert actual == document(legacy), case
            else:
                assert page.locator('script#alternate-full-graph[type="application/ld+json"]').count() == 1
                inert = page.eval_on_selector_all('script[type="application/json"]',
                    'nodes=>nodes.map(s=>JSON.parse(s.textContent))')
                assert expected['alternate-full-graph'] not in inert, case
            assert page.evaluate('window.syncGuidePageState("/botox", {mode:"focused"})')
            assert page.locator('#alternate-full-graph,#supplement').count()==0
            assert page.locator('#other-data').count() == 1, case
            if not direct:
                assert page.evaluate('window.syncGuidePageState("/", {mode:"focused"})')
                assert requests.count(guide['metadataPath']) == 1, requests
                again = page.eval_on_selector_all('head script[type="application/ld+json"]',
                    'nodes=>nodes.map(s=>[s.id,JSON.parse(s.textContent)])')
                assert len(again) == len(expected) and dict(again) == expected, case
        assert not errors,errors
        print('PASS',case)
    finally:
        context.close()

def article_variant(body, destination, case, root):
    """Keep the received HTML intact except for the graph under test."""
    tags = re.compile(rb'<script\b[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
    if case == 'missing':
        return tags.sub(b'', body)
    if case == 'swapped':
        # Same physician and same office, different canonical page.
        contact = (root / 'saeed-ghezelbash-clinic-contact-and-location.html').read_bytes()
        foreign = b''.join(tag.group() for tag in tags.finditer(contact))
        assert foreign
        return tags.sub(b'', body).replace(b'</head>', foreign + b'</head>')

    def script(doc):
        data = encode(doc).replace(b'<', b'\\u003c')
        return b'<script type="application/ld+json">' + data + b'</script>'

    for tag in tags.finditer(body):
        doc = json.loads(tag[1])
        for page in doc['@graph']:
            if (page.get('url') != ORIGIN + destination or 'mainEntity' not in page
                    or 'author' not in page):
                continue
            if case == 'wrong-subject':
                page['mainEntity'] = page['author']
            elif case == 'wrong-author':
                page['author'] = {'@id': '/#someone-else'}
            elif case == 'conflicting-reviewer':
                alternate = {'@context': doc['@context'], '@id': page['@id'],
                             'reviewedBy': {'@id': '/#someone-else'}}
                return body[:tag.end()] + script(alternate) + body[tag.end():]
            elif case == 'split':
                # Preserve the declarations in two anonymous scripts. Use a
                # fragment on the article and a root-relative physician ID.
                doc['@context'] = [doc['@context'], {'@base': ORIGIN + destination}]
                page['@id'] = page['@id'].removeprefix(ORIGIN + destination)
                page['url'] = destination
                part = {'@id': page['@id'], 'author': page.pop('author'),
                        'mainEntity': page.pop('mainEntity')}
                part['author']['@id'] = part['author']['@id'].removeprefix(ORIGIN)
                extra = {'@context': doc['@context'], '@graph': [part]}
                return body[:tag.start()] + script(extra) + script(doc) + body[tag.end():]
            else:
                raise ValueError(case)
            return body[:tag.start()] + script(doc) + body[tag.end():]
    raise AssertionError(f'No primary page in {destination}')


def exercise_delivery(browser, root, candidate=None):
    """Distinguish crawler prefixes from complete, cacheable Reader transactions."""
    old_reader = active_asset(root, 'reader')
    reader = (candidate or old_reader).read_bytes()
    search = active_asset(root, 'guide-search')
    altered = json.loads(search.read_bytes())
    if altered.get('schemaVersion') == 2:
        altered['records'][0][1] += ' test'
    else:
        altered['records'][0]['text'] += ' test'
    guide_file = active_asset(root, 'guide')
    guide_path = '/assets/' + guide_file.name
    # A valid digest and outer JSON do not establish that embedded HTML is complete.
    broken = json.loads(guide_file.read_bytes())
    broken['html'] = broken['html'][:broken['html'].rindex('</article>') // 2]
    payload = encode(broken)
    broken_path = '/assets/guide.' + hashlib.sha256(payload).hexdigest()[:12] + '.json'
    for case in ('prefix', 'stale-search', 'short-home', 'short-article',
                 'partial-status', 'range-header', 'short-deferred', 'short-fallback',
                 'article-missing', 'article-swapped', 'article-wrong-author',
                 'article-wrong-subject', 'article-conflicting-reviewer'):
        errors, requests = [], []
        destination = '/filler' if case == 'short-article' else '/'
        if case.startswith('article-'):
            destination = ('/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah'
                           if case == 'article-swapped' else '/acne-scars')
        expanding = case in ('short-deferred', 'short-fallback')
        retry = False

        def serve(route):
            parts = urlsplit(route.request.url)
            path = parts.path
            if parts.netloc == 'www.ghezelbaash.ir' and path == broken_path:
                requests.append(path)
                route.fulfill(body=payload, content_type='application/json')
                return
            f = (root / (path[1:] or 'index.html')).resolve()
            if not f.suffix:
                f = f.with_suffix('.html')
            if parts.netloc != 'www.ghezelbaash.ir' or root not in f.parents or not f.is_file():
                route.abort()
                return
            requests.append(path)
            body = f.read_bytes()
            mime = mimetypes.guess_type(f.name)[0] or 'application/octet-stream'
            status, headers = 200, {}
            if case == 'short-fallback' and path == guide_path and not retry:
                # A range response with a valid hash must still use the HTML fallback.
                status = 206
            if f == old_reader:
                body = reader
                mime = 'text/javascript'
            if f == search and case == 'stale-search':
                body = encode(altered)
            if f.suffix == '.html':
                body = body.replace(integrity(old_reader.read_bytes()), integrity(reader))
                if path == '/' and case == 'prefix':
                    body = body[:2_000_000]
                elif path == destination and case.startswith('article-'):
                    # The retry for one case is a semantically equivalent layout.
                    if not retry:
                        body = article_variant(body, path, case.removeprefix('article-'), root)
                    elif case == 'article-missing':
                        body = article_variant(body, path, 'split', root)
                elif path == destination and not retry:
                    if case in ('short-home', 'short-article', 'short-fallback', 'short-deferred'):
                        end = body.rindex(b'</article>')
                        start = max(body.index(b'<article'), body.rfind(b'</script>', 0, end))
                        body = body[:(start + end) // 2]
                    elif case == 'partial-status':
                        status = 206
                    elif case == 'range-header':
                        headers['Content-Range'] = f'bytes 0-{len(body)-1}/{len(body)}'
                mime = 'text/html; charset=utf-8'
            route.fulfill(body=body, content_type=mime, status=status, headers=headers)

        context = browser.new_context(service_workers='block')
        context.route('**/*', serve)
        try:
            page = context.new_page()
            page.on('pageerror', lambda e: errors.append(str(e)))
            initial = '/' if case in ('prefix', 'stale-search') else '/botox'
            page.goto(ORIGIN+initial, wait_until='domcontentloaded')
            if initial == '/':
                assert 'قزلباش' in page.locator('main h1').first.inner_text()
            if case == 'prefix':
                # Inspect the crawler prefix as HTML. It may end in the article,
                # before a deferred script or the site's interactive controls.
                guide = json.loads(active_asset(root, 'guide').read_bytes())
                meta = json.loads((root / guide['metadataPath'][1:]).read_bytes())
                active = page.eval_on_selector_all('script[type="application/ld+json"]',
                    'nodes=>nodes.map(s=>JSON.parse(s.textContent))')
                assert active and active == [document(s) for s in meta['scripts']]
            elif case == 'stale-search':
                assert page.evaluate('window.guideReaderState().documentReady')
                accepted = page.evaluate("window.ensureGuideSearchManifest().then(() => true, () => false)")
                assert '/assets/'+search.name in requests, requests
                assert not accepted, case
            else:
                marker = page.locator('meta[name="guide-reader-resource"]')
                if case == 'short-deferred':
                    marker.evaluate('(m, p) => m.content = p', broken_path)
                def navigate():
                    if expanding:
                        return page.evaluate('window.expandCompleteGuide()')
                    return page.evaluate('path => window.syncGuidePageState(path)', destination)
                def identity():
                    return page.evaluate("""() => [
                        window.guideReaderState().committedPath,
                        document.querySelector('link[rel=canonical]').href,
                        document.querySelector('main h1').textContent,
                        document.querySelector('main article').getAttribute('itemid'),
                        [...document.querySelectorAll('script[type="application/ld+json"]')].map(s => s.textContent)
                    ]""")
                original = identity()
                assert not navigate(), case
                assert identity() == original, case
                if expanding:
                    assert page.evaluate('window.guideReaderState().fullSourceStatus') == 'error', case
                if case == 'short-deferred':
                    assert broken_path in requests, case
                    marker.evaluate('(m, p) => m.content = p', guide_path)
                else:
                    assert destination in requests, case
                retry = True
                requests.clear()
                assert navigate(), case
                assert (guide_path if expanding else destination) in requests, case
                target = initial if expanding else destination
                assert page.locator('link[rel=canonical]').get_attribute('href') == ORIGIN+target, case
                if case.startswith('article-'):
                    restored = page.eval_on_selector_all('script[type="application/ld+json"]',
                        'nodes=>nodes.map(s=>JSON.parse(s.textContent))')
                    assert any(node.get('url') in (target, ORIGIN+target)
                               for doc in restored for node in doc['@graph']), case
                    if case == 'article-missing':
                        assert len(restored) >= 2, 'Reader lost the split subject'
                if expanding:
                    assert page.evaluate('window.guideReaderState().readerMode') == 'expanded', case
            assert not errors, errors
            print('PASS', case)
        finally:
            context.close()


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dist',type=Path)
    parser.add_argument('--candidate',type=Path)
    parser.add_argument('--chromium')
    parser.add_argument('--observe', action='store_true', help='Report how an earlier reader handles compatible structures')
    args=parser.parse_args()
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=args.chromium,headless=True)
        try:
            cases = ['direct', 'deferred', 'legacy', 'split-profile']
            if not args.observe:
                cases.extend(['legacy-v2', 'missing-profile', 'bad-graph', 'duplicate', 'wrong-subject'])
                for variant_name in ('singleton', 'embedded', 'id-only', 'wrong-nested', 'wrong-type', 'wrong-base'):
                    cases.extend(['direct-'+variant_name, variant_name])
                exercise_delivery(browser, args.dist.resolve(), args.candidate)
            for case in cases:
                exercise(browser, args.dist.resolve(), args.candidate, case, args.observe)
        finally:
            browser.close()
