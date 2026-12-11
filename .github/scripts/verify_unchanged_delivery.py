#!/usr/bin/env python3
"""Verify the sealed Pages inventory and representative HTML revalidation."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from threading import local
from time import sleep
from urllib.parse import quote, urljoin, urlsplit
from uuid import uuid4

import requests

CONTROLS = {'_headers', '_redirects', '_routes.json', '_worker.js'}
HTML_ROUTES = {'/': 'index.html', '/botox': 'botox.html'}
REDIRECTS = {'/index.html': '/', '/botox.html': '/botox', '/botox/': '/botox'}
CACHE = 'public, max-age=0, must-revalidate'
TRANSIENT = {429, 502, 503, 504}
POLICIES = (
    'Content-Security-Policy', 'X-Content-Type-Options', 'X-Frame-Options', 'Referrer-Policy',
    'Cross-Origin-Opener-Policy', 'Origin-Agent-Cluster', 'Permissions-Policy',
    'Strict-Transport-Security', 'Content-Signal',
)
CLIENT = local()


class DeliveryError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise DeliveryError(message)


def digest(body):
    return hashlib.sha256(body).hexdigest()


def tokens(value):
    return {item.strip().lower() for item in (value or '').split(',')}


def fetch(origin, path, encoding='identity', etag=None, method='GET'):
    if not hasattr(CLIENT, 'session'):
        CLIENT.session = requests.Session()
    headers = {'Accept-Encoding': encoding, 'Cache-Control': 'no-cache', 'Pragma': 'no-cache'}
    if etag is not None:
        headers['If-None-Match'] = etag
    for attempt in range(3):
        try:
            response = CLIENT.session.request(method, origin + path, headers=headers, timeout=(12, 60), allow_redirects=False)
        except requests.RequestException:
            if attempt == 2:
                raise
        else:
            if response.status_code not in TRANSIENT or attempt == 2:
                return response
        sleep(2 * (attempt + 1))
    raise DeliveryError(f'{path}: exhausted HTTP retries')


class Head(HTMLParser):
    def __init__(self, body):
        super().__init__(convert_charrefs=True)
        self.canonicals = []
        self.robots = []
        self.feed(body.decode('utf-8').split('</head>', 1)[0])
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'link' and 'canonical' in (attrs.get('rel') or '').lower().split():
            self.canonicals.append(attrs.get('href'))
        if tag == 'meta' and (attrs.get('name') or '').lower() == 'robots':
            self.robots.extend(tokens(attrs.get('content')))


def path_for_file(name, missing):
    if name == '404.html':
        return missing
    if name == 'index.html':
        return '/'
    if name.endswith('.html'):
        name = name[:-5]
    return '/' + quote(name, safe='/')


def verify_body(response, status, expected, path):
    require(response.status_code == status, f'{path}: HTTP {response.status_code}, expected {status}')
    data = response.content
    sha = digest(data)
    require(len(data) == expected['bytes'] and sha == expected['sha256'],
            f'{path}: got {len(data)} bytes SHA-256 {sha}, expected {expected}')
    return {'status': status, 'bytes': len(data), 'sha256': sha}


def inventory(dist):
    manifest = dist / 'integrity-manifest.json'
    raw = manifest.read_bytes()
    sealed = json.loads(raw)
    require(sealed['algorithm'] == 'sha256', 'Local manifest is not SHA-256')
    listed = sealed['files']
    require(all(name.startswith('/') for name in listed), 'Local manifest contains an unrooted filename')
    require('/integrity-manifest.json' not in listed, 'Local manifest unexpectedly references itself')
    on_disk = {p.relative_to(dist).as_posix() for p in dist.rglob('*') if p.is_file()}
    expected = {name[1:] for name in listed} | {'integrity-manifest.json'}
    require(on_disk == expected, f'Local dist does not match its manifest: missing {sorted(expected - on_disk)}; extra {sorted(on_disk - expected)}')
    entries = {}
    for name in sorted(on_disk):
        file = dist / name
        require(not file.is_symlink(), f'Local dist entry is a symlink: {name}')
        data = file.read_bytes()
        metadata = {'bytes': len(data), 'sha256': digest(data)}
        if name != 'integrity-manifest.json':
            require(all(listed['/' + name][key] == value for key, value in metadata.items()), f'Local seal mismatch: {name}')
        entries[name] = metadata
    require(CONTROLS <= entries.keys(), 'Local dist is missing a deployment control')
    require(len(entries) - len(CONTROLS) == 185, 'Expected exactly 185 public files in the reviewed release')
    return entries


def site_policies(dist):
    policy_block = (dist / '_headers').read_text(encoding='utf-8').split('\n\n', 1)[0].splitlines()
    require(policy_block[0] == '/*', 'Could not read the global Pages header policy')
    defined = dict(line.strip().split(': ', 1) for line in policy_block[1:])
    return {key: defined[key] for key in POLICIES}


def verify_error(response, expected, path):
    result = verify_body(response, 404, expected, path)
    head = Head(response.content)
    require(not head.canonicals and 'noindex' in head.robots, f'{path}: incorrect 404 metadata')
    require(response.headers.get('Cache-Control') == 'no-store', f'{path}: 404 is cacheable')
    require('noindex' in tokens(response.headers.get('X-Robots-Tag')), f'{path}: missing 404 robots policy')
    return result


def verify_html(origin, path, expected, canonical, policies, preview):
    def policy(response):
        for key, value in policies.items():
            require(response.headers.get(key) == value, f'{path}: {response.status_code} {key} differs from sealed policy')
        robots = tokens(response.headers.get('X-Robots-Tag'))
        if preview:
            require('noindex' in robots, f'{path}: preview lacks noindex')
        else:
            require(not (robots & {'noindex', 'nofollow', 'none'}), f'{path}: normal production HTML is excluded from indexing or follow')
        require('accept-encoding' in tokens(response.headers.get('Vary')), f'{path}: missing Vary: Accept-Encoding')
        require(response.headers.get('Cache-Control') == CACHE, f'{path}: HTTP {response.status_code} cache policy differs')
        require('Content-Digest' not in response.headers, f'{path}: unexpected HTML Content-Digest')

    def tag(response):
        value = response.headers.get('ETag', '')
        require(re.fullmatch(r'(?:W/)?"[!#-~]+"', value), f'{path}: HTTP {response.status_code} did not provide a valid ETag')
        return value

    outcomes = {}
    identity_tag = None
    for encoding in ('identity', 'gzip', 'br'):
        ordinary = fetch(origin, path, encoding)
        matched = verify_body(ordinary, 200, expected, path)
        policy(ordinary)
        require(ordinary.headers.get('Content-Type', '').split(';', 1)[0] == 'text/html', f'{path}: incorrect HTML media type')
        actual_encoding = ordinary.headers.get('Content-Encoding', 'identity')
        require(actual_encoding == encoding, f'{path}: wanted {encoding}, received {actual_encoding}')
        normal_tag = tag(ordinary)
        if encoding == 'identity':
            require(not normal_tag.startswith('W/'), f'{path}: identity ETag is weak')
            identity_tag = normal_tag
        require(normal_tag.removeprefix('W/') == identity_tag, f'{path}: encodings return different opaque ETags')
        head = Head(ordinary.content)
        require(head.canonicals == [canonical] and 'index' in head.robots and 'noindex' not in head.robots,
                f'{path}: unexpected HTML canonical or robots metadata')

        conditional = fetch(origin, path, encoding, normal_tag)
        require(conditional.status_code == 304 and not conditional.content, f'{path}: matching {encoding} ETag did not yield an empty 304')
        policy(conditional)
        conditional_tag = tag(conditional)
        require(conditional_tag == normal_tag,
                f'{path}: {encoding} 304 ETag {conditional_tag} differs from its 200 ETag {normal_tag}')
        require(conditional.headers.get('Cache-Control') == ordinary.headers.get('Cache-Control'),
                f'{path}: matching {encoding} ETag lost its cache policy')
        head_response = fetch(origin, path, encoding, normal_tag, method='HEAD')
        require(head_response.status_code == 304 and not head_response.content, f'{path}: matching {encoding} HEAD did not yield an empty 304')
        policy(head_response)
        require(tag(head_response) == normal_tag, f'{path}: matching {encoding} HEAD changed ETag')

        miss = fetch(origin, path, encoding, f'"delivery-verification-{uuid4().hex}"')
        verify_body(miss, 200, expected, path)
        policy(miss)
        require(tag(miss) == normal_tag and miss.headers.get('Content-Encoding', 'identity') == actual_encoding,
                f'{path}: mismatched {encoding} ETag altered the normal response')
        outcomes[encoding] = {
            **matched, 'etag': normal_tag, 'cacheControl': ordinary.headers['Cache-Control'],
            'matchingStatus': conditional.status_code, 'matchingETag': conditional_tag,
            'matchingCacheControl': conditional.headers['Cache-Control'], 'matchingHeadStatus': head_response.status_code,
            'mismatchedStatus': miss.status_code,
        }
    return {'canonical': canonical, 'responses': outcomes}


def verify_redirect(origin, path, destination, canonical, preview):
    response = fetch(origin, path)
    location = response.headers.get('Location', '')
    require(response.status_code in {301, 308} and location and
            urljoin(origin + path, location) == origin + destination,
            f'{path}: unsafe redirect HTTP {response.status_code}, location {location!r}')
    if preview:
        require('noindex' in tokens(response.headers.get('X-Robots-Tag')), f'{path}: preview redirect lacks noindex')
    if path == '/index.html':
        require(re.search(r'<'+re.escape(canonical)+r'>;\s*rel="?canonical\b', response.headers.get('Link', '')),
                f'{path}: redirect canonical Link differs')
    return {'status': response.status_code, 'location': location, 'destination': destination}


def verify(dist, origin):
    parts = urlsplit(origin)
    require(parts.scheme == 'https' and parts.hostname and not (parts.username or parts.password or parts.query or parts.fragment)
            and parts.path in {'', '/'}, 'Provide an HTTPS origin without a path, user info or query')
    origin = f'{parts.scheme}://{parts.netloc}'
    preview = parts.hostname.endswith('.pages.dev')
    canonicals = {path: Head((dist / name).read_bytes()).canonicals for path, name in HTML_ROUTES.items()}
    require(all(len(values) == 1 and values[0] for values in canonicals.values()), 'Invalid local HTML canonical markup')
    canonical_origin = canonicals['/'][0].rstrip('/')
    require(urlsplit(canonical_origin).scheme == 'https' and not urlsplit(canonical_origin).path and
            all(values == [canonical_origin + path] for path, values in canonicals.items()), 'Local canonical route mismatch')
    require(preview or canonical_origin == origin, 'Production origin differs from the sealed HTML canonicals')
    entries = inventory(dist)
    policies = site_policies(dist)
    missing = '/__release_delivery_missing_' + uuid4().hex
    public = {name: path_for_file(name, missing) for name in entries if name not in CONTROLS}
    require(len(set(public.values())) == len(public), 'Duplicate public URL in sealed dist')

    def check_file(item):
        name, path = item
        try:
            response = fetch(origin, path)
            result = (verify_error(response, entries[name], path) if name == '404.html'
                      else verify_body(response, 200, entries[name], path))
        except (DeliveryError, requests.RequestException) as error:
            result = {'error': str(error)}
        return name, {'path': path, **result}

    with ThreadPoolExecutor(max_workers=8) as pool:
        delivery = dict(pool.map(check_file, public.items()))
    failures = {name: row['error'] for name, row in delivery.items() if 'error' in row}
    require(not failures, f'Public inventory failures: {json.dumps(failures, ensure_ascii=False)}')
    controls = {name: verify_error(fetch(origin, '/' + name), entries['404.html'], '/' + name)['status']
                for name in sorted(CONTROLS)}
    html = {path: verify_html(origin, path, entries[name], canonicals[path][0], policies, preview)
            for path, name in HTML_ROUTES.items()}
    redirects = {path: verify_redirect(origin, path, target, canonicals[target][0], preview)
                 for path, target in REDIRECTS.items()}
    verify_body(fetch(origin, '/integrity-manifest.json'), 200, entries['integrity-manifest.json'], '/integrity-manifest.json')
    return {'status': 'PASS', 'checkedAtUTC': datetime.now(timezone.utc).isoformat(), 'origin': origin,
            'publicFilesVerified': len(delivery), 'controlHTTPStatus': controls, 'previewNoindex': preview,
            'manifestSHA256': entries['integrity-manifest.json']['sha256'], 'html': html,
            'redirects': redirects, 'files': delivery}


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('dist', type=Path)
    parser.add_argument('origin')
    parser.add_argument('--report', type=Path)
    args = parser.parse_args()
    try:
        results = verify(args.dist.resolve(), args.origin)
    except (DeliveryError, OSError, ValueError, KeyError, requests.RequestException) as error:
        results = {'status': 'FAIL', 'origin': args.origin, 'error': str(error)}
    payload = json.dumps(results, ensure_ascii=False, indent=2) + '\n'
    if args.report:
        args.report.write_text(payload, encoding='utf-8')
        print(json.dumps({key: value for key, value in results.items() if key != 'files'}, ensure_ascii=False))
    else:
        print(payload, end='')
    raise SystemExit(0 if results['status'] == 'PASS' else 1)
