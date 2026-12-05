"""Compare the CDN's conditional responses and byte ranges to the reviewed site."""
import base64
import hashlib
import json
from pathlib import Path
import sys

import requests


def verify_conditional_delivery(website, origin):
    website = Path(website)
    routes = json.loads((website / '_routes.json').read_bytes())['include']
    eligible = json.loads((website / 'content-digest-eligibility.json').read_bytes())['eligible']
    assert set(eligible) <= set(routes)
    assert {'/integrity-manifest.json', '/release-provenance.json', '/content-digest-eligibility.json'} <= set(routes)
    results = {}
    with requests.Session() as session:
        session.headers.update({'Accept-Encoding': 'identity', 'Cache-Control': 'no-cache'})
        for path in routes:
            url = origin.rstrip('/') + path
            content = (website / path.lstrip('/')).read_bytes()
            if path in eligible:
                if path.endswith(('.mp4', '.webm')):
                    continue  # The release's video diagnostics exercise these separately.
                sample = content[:128]
                response = session.get(url, headers={'Range': 'bytes=0-127'}, timeout=60)
                assert response.status_code == 206 and response.content == sample, (path, response.status_code)
                assert response.headers.get('Content-Range') == f'bytes 0-{len(sample)-1}/{len(content)}', path
                digest = base64.b64encode(hashlib.sha256(sample).digest()).decode()
                assert response.headers.get('Content-Digest') == f'sha-256=:{digest}:', path
                results[path] = {'rangeStatus': 206, 'partialSHA256': hashlib.sha256(sample).hexdigest()}
            else:
                full = session.get(url, timeout=60)
                assert full.status_code == 200 and full.content == content, (path, full.status_code)
                etag = full.headers.get('ETag')
                assert etag, (path, 'Missing ETag on full response')
                conditional = session.get(url, headers={'If-None-Match': etag}, timeout=60)
                assert conditional.status_code == 304 and not conditional.content, (path, conditional.status_code)
                assert conditional.headers.get('ETag') == etag and 'Content-Digest' not in conditional.headers, path
                results[path] = {'conditionalStatus': 304, 'ETag': etag}
    return results


if __name__ == '__main__':
    print(json.dumps(verify_conditional_delivery(Path(sys.argv[1]), sys.argv[2]), indent=2))
