"""One-time scoped cache rule for the sealed production release of PR 509."""
import base64
import hashlib
import json
import os
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ACCOUNT = '884d1d90bd1fb6ecca14992c6c60d677'
DOMAIN = 'ghezelbaash.ir'
SITE = 'https://www.' + DOMAIN
ELIGIBILITY_SHA = '2e97da64f3ecce0e10aabfb234d8bffd1bd4ed718bd8edee2dbba085a796033a'
REF = 'doctor_site_pr509_range_response_digest'
PHASE = 'http_request_cache_settings'


def cf(method, path, payload=None):
    if not path.startswith('/zones'):
        raise ValueError('Unexpected Cloudflare endpoint')
    request = Request('https://api.cloudflare.com/client/v4' + path, method=method,
                      headers={'Authorization': 'Bearer ' + os.environ['CLOUDFLARE_API_TOKEN'],
                               'Content-Type': 'application/json'},
                      data=json.dumps(payload).encode() if payload is not None else None)
    try:
        with urlopen(request, timeout=30) as response:
            result = json.load(response)
    except HTTPError as exc:
        try:
            errors = json.load(exc).get('errors', [])
        except ValueError:
            errors = []
        codes = [item.get('code') for item in errors]
        if exc.code == 404 and 10003 in codes and path.endswith('/entrypoint') and method == 'GET':
            return None
        raise RuntimeError(f'Cloudflare {method} {path.split("?")[0]} returned HTTP {exc.code}, codes {codes}') from None
    if not result.get('success'):
        raise RuntimeError('Unsuccessful Cloudflare API response')
    return result['result']


def build_rule():
    with urlopen(SITE + '/content-digest-eligibility.json', timeout=30) as response:
        body = response.read()
    assert hashlib.sha256(body).hexdigest() == ELIGIBILITY_SHA, 'Unexpected live asset inventory'
    eligible = json.loads(body)['eligible']
    paths = sorted(path for path in eligible if not path.endswith(('.mp4', '.webm')))
    assert len(eligible) == 61 and len(paths) == 53
    literal_paths = ' '.join(json.dumps(path) for path in paths)
    expression = ('http.host eq "www.ghezelbaash.ir" and http.request.method eq "GET" '
                  'and any(http.request.headers["range"][*] ne "") '
                  f'and http.request.uri.path in {{{literal_paths}}}')
    assert len(expression.encode()) <= 4096
    return {'ref': REF, 'action': 'set_cache_settings', 'action_parameters': {'cache': False},
            'description': 'Preserve partial-body digests for 53 sealed website assets',
            'enabled': True, 'expression': expression}


def repair(zone, rule):
    base = f'/zones/{zone}/rulesets'
    entry = f'{base}/phases/{PHASE}/entrypoint'
    before = cf('GET', entry)
    rules = (before or {}).get('rules', [])
    existing = [r for r in rules if r.get('ref') == REF]
    if existing:
        if len(existing) != 1 or any(existing[0].get(k) != v for k, v in rule.items()):
            raise RuntimeError('Existing named rule differs; refusing to overwrite it')
    elif before:
        cf('POST', base + '/' + before['id'] + '/rules', rule)
    else:
        cf('POST', base, {'name': 'Zone cache settings', 'kind': 'zone', 'phase': PHASE, 'rules': [rule]})
    current = cf('GET', entry)['rules']
    matched = [r for r in current if r.get('ref') == REF]
    assert len(matched) == 1 and all(matched[0].get(k) == v for k, v in rule.items())
    # No collection replacement, edits to unrelated rules or implicit reordering.
    assert [r['id'] for r in current if r.get('ref') != REF] == [r['id'] for r in rules if r.get('ref') != REF]
    print('Confirmed targeted cache rule', matched[0]['id'])


def check_range():
    req = Request(SITE + '/apple-touch-icon.png',
                  headers={'Range': 'bytes=0-127', 'Accept-Encoding': 'identity'})
    with urlopen(req, timeout=20) as res:
        sample = res.read()
        digest = base64.b64encode(hashlib.sha256(sample).digest()).decode()
        return (res.status == 206 and len(sample) == 128 and
                res.headers.get('Content-Digest') == f'sha-256=:{digest}:')


def main():
    rule = build_rule()
    zones = cf('GET', '/zones?' + urlencode({'name': DOMAIN, 'account.id': ACCOUNT, 'status': 'active'}))
    assert len(zones) == 1 and zones[0]['name'] == DOMAIN and zones[0]['account']['id'] == ACCOUNT, 'Zone unavailable to the configured token'
    zone = zones[0]['id']
    assert re.fullmatch('[a-f0-9]{32}', zone)
    repair(zone, rule)
    for attempt in range(10):
        if check_range():
            print('Observed correct SHA-256 on production icon partial response')
            return
        if attempt < 9:
            time.sleep(10)
    raise RuntimeError('Rule installed, but public partial digest still differs; inspect the zone and Worker cache layers')


if __name__ == '__main__':
    main()
