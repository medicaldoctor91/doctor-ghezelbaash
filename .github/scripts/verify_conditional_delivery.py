"""Compare the CDN's conditional responses and byte ranges to the reviewed site."""
import base64
import hashlib
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit
import uuid
from xml.etree import ElementTree

import requests


def verify_range(session, url, content, first, last):
    expected = content[first:last + 1]
    response = session.get(url, headers={'Range': f'bytes={first}-{last}'}, timeout=60)
    received_digest = response.headers.get('Content-Digest')
    digest = base64.b64encode(hashlib.sha256(expected).digest()).decode()
    cache = response.headers.get('CF-Cache-Status')
    assert response.status_code == 206 and response.content == expected, (url, response.status_code, cache)
    assert response.headers.get('Content-Range') == f'bytes {first}-{last}/{len(content)}', url
    assert received_digest == f'sha-256=:{digest}:', (url, first, last, received_digest, digest, cache)
    return {'range': [first, last], 'sha256': hashlib.sha256(expected).hexdigest(), 'cacheStatus': cache}


def verify_conditional_delivery(website, origin):
    website = Path(website)
    routes = json.loads((website / '_routes.json').read_bytes())['include']
    def routed(path):
        return any(path == rule or rule.endswith('*') and path.startswith(rule[:-1]) for rule in routes)
    eligible = json.loads((website / 'content-digest-eligibility.json').read_bytes())['eligible']
    assert all(routed(path) for path in eligible)
    assert {'/integrity-manifest.json', '/release-provenance.json', '/content-digest-eligibility.json'} <= set(routes)
    sitemap = ElementTree.parse(website / 'sitemap.xml')
    html_paths = {urlsplit(loc.text).path for loc in sitemap.findall('{*}url/{*}loc')}
    html_paths = {path for path in html_paths if routed(path)}
    paths = sorted({rule for rule in routes if not rule.endswith('*')} | set(eligible) | html_paths)
    results = {}
    probe = uuid.uuid4().hex
    with requests.Session() as session:
        session.headers.update({'Accept-Encoding': 'identity', 'Cache-Control': 'no-cache'})
        for path in paths:
            url = origin.rstrip('/') + path
            filename = path.lstrip('/')
            if path in html_paths:
                filename = filename + '.html' if filename else 'index.html'
            content = (website / filename).read_bytes()
            if path in eligible:
                end = min(len(content), 128) - 1
                fresh_url = f'{url}?release-range-probe={probe}'
                canonical = verify_range(session, url, content, 0, end)
                first = verify_range(session, fresh_url, content, 0, end)
                full = session.get(fresh_url, timeout=60)
                assert full.status_code == 200 and full.content == content, (path, full.status_code)
                last = verify_range(session, fresh_url, content, max(0, len(content) - 17), len(content) - 1)
                results[path] = {'rangeStatus': 206, 'partialSHA256': canonical['sha256'],
                                 'canonical': canonical, 'freshQuery': first, 'afterFullGet': last}
            else:
                full = session.get(url, timeout=60)
                assert full.status_code == 200 and full.content == content, (path, full.status_code)
                etag = full.headers.get('ETag')
                assert etag, (path, 'Missing ETag on full response')
                conditional = session.get(url, headers={'If-None-Match': etag}, timeout=60)
                assert conditional.status_code == 304 and not conditional.content, (path, conditional.status_code)
                assert conditional.headers.get('ETag') == etag and 'Content-Digest' not in conditional.headers, path
                if path in html_paths:
                    assert conditional.headers.get('Cache-Control') == full.headers.get('Cache-Control'), path
                results[path] = {'conditionalStatus': 304, 'ETag': etag}
    return results


if __name__ == '__main__':
    print(json.dumps(verify_conditional_delivery(Path(sys.argv[1]), sys.argv[2]), indent=2))
