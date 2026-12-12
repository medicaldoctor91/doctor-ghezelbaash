"""Offline Chromium mutation checks. No files in dist are written.
python3 tests/reader_mutation.py dist
"""
import argparse
import base64
import hashlib
import json
import mimetypes
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

ORIGIN = 'https://www.ghezelbaash.ir'

def encode(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()

def integrity(data):
    return b'sha384-' + base64.b64encode(hashlib.sha384(data).digest())

def exercise(browser, root, candidate, case, observe=False):
    old_reader = next(root.glob('assets/reader.*.js'))
    reader = (candidate or old_reader).read_bytes()
    guide_file = next(root.glob('assets/guide.*.json'))
    guide = json.loads(guide_file.read_bytes())
    meta = json.loads((root / guide['metadataPath'][1:]).read_bytes())
    graph = meta['canonicalGraph']
    original_graph_id = graph['id']
    graph['id'] = 'alternate-full-graph'
    original = meta['scripts']
    active = [dict(e,id=f'structured-data-{i}') for i,e in enumerate(original)]
    extra = {'id':'supplement','text':encode({'@context':'https://schema.org','@type':'WebSite','url':ORIGIN+'/'}).decode()}
    meta['scripts'] = [extra, *active]
    if case == 'split-profile':
        profile = next(s for s in active if 'ProfilePage' in s['text'])
        data = json.loads(profile['text'])
        node = next(n for n in data.get('@graph', [data])
                    if 'ProfilePage' in str(n.get('@type')))
        subject = node.pop('mainEntity')
        profile['text'] = encode(data).decode()
        meta['scripts'].append({'id':'subject', 'text':encode({
            '@context':data['@context'], '@id':node['@id'], 'mainEntity':subject
        }).decode()})
    if case == 'wrong-subject':
        extra['text'] = encode({'@context':'https://schema.org','@type':'ProfilePage',
                               'url':ORIGIN+'/', 'mainEntity':{'@id':ORIGIN+'/#unrelated'}}).decode()
    if case == 'missing-profile':
        meta['scripts'] = [extra]
    if case == 'duplicate':
        extra['id'] = active[0]['id']
    if case == 'bad-graph':
        graph['document']['@graph'] = []
    if case == 'legacy':
        meta['schemaVersion'] = 1
        graph['text'] = encode(graph.pop('document')).decode()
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
            if path == '/':
                body = body.replace(f'id="{original_graph_id}"'.encode(),f'id="{graph["id"]}"'.encode())
                for old,new in zip(original,active):
                    body = body.replace(f'id="{old["id"]}"'.encode(),f'id="{new["id"]}"'.encode())
                body = body.replace(b'</head>',f'<script type="application/ld+json" id="supplement">{extra["text"]}</script></head>'.encode())
            mime = 'text/html; charset=utf-8'
        route.fulfill(body=body,content_type=mime)
    context = browser.new_context(service_workers='block')
    context.route('**/*',serve)
    try:
        page = context.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(ORIGIN+'/botox',wait_until='domcontentloaded')
        if case != 'direct':
            assert page.evaluate('window.expandCompleteGuide()'), case
        success = page.evaluate('window.syncGuidePageState("/", {mode:"focused"})')
        if case != 'direct':
            assert guide['metadataPath'] in requests, requests
        else:
            assert '/' in requests, requests
        if observe:
            print('Previous runtime accepted variant:', case, success)
            return
        if case in ('missing-profile','bad-graph','duplicate','wrong-subject'):
            assert not success, case
            assert page.locator('link[rel=canonical]').get_attribute('href')==ORIGIN+'/botox'
        else:
            assert success,case
            restored = page.eval_on_selector_all('head script[type="application/ld+json"]','nodes=>nodes.map(s=>[s.id,JSON.parse(s.textContent)])')
            assert dict(restored)=={s['id']:json.loads(s['text']) for s in meta['scripts']}
            actual = page.eval_on_selector('#alternate-full-graph','s=>JSON.parse(s.textContent)')
            assert actual == (graph['document'] if 'document' in graph else json.loads(graph['text']))
            assert page.evaluate('window.syncGuidePageState("/botox", {mode:"focused"})')
            assert page.locator('#alternate-full-graph,#supplement').count()==0
        assert not errors,errors
        print('PASS',case)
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
                cases.extend(['missing-profile', 'bad-graph', 'duplicate', 'wrong-subject'])
            for case in cases:
                exercise(browser, args.dist.resolve(), args.candidate, case, args.observe)
        finally:
            browser.close()
