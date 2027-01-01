#!/usr/bin/env python3
"""Read-only checks for the extracted ghezelbaash.ir distribution.

Python 3.9+ standard library and Node's built-in compression codecs. No source
checkout, package installation, site JavaScript execution, network access,
rebuild, sealing, or deployment is used.
This checks the current artifact format; it is not a general browser or Pages
emulator. Unsupported future formats fail or are reported rather than guessed.
"""
import argparse
import base64
from collections import Counter, defaultdict
from datetime import datetime, timezone
import fnmatch
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path, PurePosixPath
import re
from urllib.parse import unquote, urljoin, urlsplit

if __package__:
    from . import strict_json
    from .encoded_variants import validate_bindings
    from .search_projection import decode_search
else:
    import strict_json
    from encoded_variants import validate_bindings
    from search_projection import decode_search


RESOURCE_RELS = {'stylesheet', 'icon', 'apple-touch-icon', 'mask-icon',
                 'manifest', 'preload', 'prefetch', 'modulepreload'}
RESOURCE_METAS = {'guide-reader-resource', 'guide-search-resource'}


class Document(HTMLParser):
    def __init__(self, label, base_url):
        super().__init__(convert_charrefs=True)
        self.label, self.base_url = label, base_url
        self.references, self.integrity, self.signatures = [], [], []
        self.focused = self.reader_resource = self.in_body = False
        self.scope_text, self.scopes = None, []

    def add(self, value, category, attribute, relation=''):
        if value:
            self.references.append({'source': self.label, 'url': value,
                                    'base': self.base_url, 'category': category,
                                    'attribute': attribute, 'relation': relation})

    def handle_starttag(self, tag, attributes):
        a = dict(attributes)
        if tag == 'html':
            self.focused = a.get('data-route-view') == 'focused'
        if tag == 'body':
            self.in_body = True
        if tag == 'meta' and a.get('name') in RESOURCE_METAS:
            self.reader_resource = True
        if a.get('id') == 'guide-reader-scope':
            if tag == 'script' and not a.get('src'):
                self.scope_text = []
            else:
                self.scopes.append(None)
        if tag == 'base' and a.get('href'):
            self.base_url = urljoin(self.base_url, a['href'])
        for attribute in ('src', 'poster', 'data-poster'):
            self.add(a.get(attribute), 'resource', tag + '@' + attribute)
        for attribute in ('srcset', 'imagesrcset'):
            # Authored srcsets in this artifact use ordinary local URLs.
            for candidate in (a.get(attribute) or '').split(','):
                if candidate.strip():
                    self.add(candidate.strip().split()[0], 'resource',
                             tag + '@' + attribute)
        if a.get('href'):
            relations = set((a.get('rel') or '').lower().split())
            category = ('navigation' if tag in ('a', 'area') else
                        'resource' if tag == 'link' and relations & RESOURCE_RELS
                        else 'metadata')
            self.add(a['href'], category, tag + '@href', a.get('rel', ''))
        if tag == 'meta' and a.get('name') in RESOURCE_METAS:
            self.add(a.get('content'), 'resource', 'meta@' + a['name'])
        if tag == 'meta' and a.get('name') == 'guide-source-signature':
            self.signatures.append(None if self.in_body else a.get('content'))
        needs_sri = (tag == 'script' and a.get('src') or
                     tag == 'link' and a.get('href') and 'stylesheet' in relations)
        if needs_sri or a.get('integrity'):
            self.integrity.append({'source': self.label, 'base': self.base_url,
                                   'url': a.get('src') or a.get('href'),
                                   'integrity': a.get('integrity') or ''})

    handle_startendtag = handle_starttag

    def handle_data(self, data):
        if self.scope_text is not None:
            self.scope_text.append(data)

    def handle_endtag(self, tag):
        if tag == 'script' and self.scope_text is not None:
            self.scopes.append(''.join(self.scope_text))
            self.scope_text = None

    def reader_error(self):
        """Match the source binding checked on focused navigation by the Reader.
        This is a signature check only. DOM range resolution belongs in browser tests.
        """
        home = self.label == 'index.html' or self.label.endswith('#html')
        if not (self.focused or self.reader_resource or self.signatures or self.scopes
                or self.scope_text is not None):
            return None
        if len(self.signatures) != 1 or not (self.signatures[0] or '').strip():
            return 'Expected one nonempty Reader source marker before the body'
        if home and not self.focused and not self.scopes and self.scope_text is None:
            return None
        if len(self.scopes) != 1 or self.scope_text is not None or not self.scopes[0]:
            return 'Expected one complete inline Reader scope'
        try:
            scope = strict_json.loads(self.scopes[0])
        except ValueError:
            return 'Invalid Reader scope JSON'
        if not isinstance(scope, dict) or scope.get('sourceSignature') != self.signatures[0]:
            return 'Reader scope differs from page source signature'
        return None


def reader_release_error(signatures, documents, references):
    """One signature across live HTML. Pinned Reader bundles must be self-contained."""
    if not signatures:
        return None
    live = {sig for sig, names in signatures.items() if any(n.endswith('.html') for n in names)}
    if len(live) != 1:
        return 'inconsistent sourceSignature values across HTML'
    links = defaultdict(list)
    for ref in references:
        if ref['attribute'] in ('meta@guide-reader-resource', 'meta@guide-search-resource', 'metadataPath'):
            links[ref['source'], ref['attribute']].append(ref['url'])
    markers = {doc.label: doc.signatures for doc in documents}
    for sig, names in signatures.items():
        # Changing only structured data rotates the guide and its metadata.
        # Both shells use the same article/search signature, including old tabs.
        assets = defaultdict(list)
        for name in names:
            if name.endswith('.html'):
                continue
            match = re.fullmatch(r'assets/(guide|guide-search|guide-meta)\.[a-f0-9]{12}\.json', name)
            if not match:
                return f'unknown Reader asset {name}'
            assets[match[1]].append(name)
        if set(assets) != {'guide', 'guide-search', 'guide-meta'} or len(assets['guide-search']) != 1:
            return f'incomplete Reader release {sig}'
        search = '/' + assets['guide-search'][0]
        metadata = []
        shells = set()
        for shell in assets['guide']:
            target = links[shell, 'metadataPath']
            if (len(target) != 1 or markers.get(shell + '#html') != [sig]
                    or links[shell + '#html', 'meta@guide-search-resource'] != [search]):
                return f'mixed Reader bundle at {shell}'
            metadata.append(target[0])
            shells.add('/' + shell)
        if (len(shells) != len(assets['guide']) or len(set(metadata)) != len(metadata)
                or sorted(metadata) != sorted('/' + path for path in assets['guide-meta'])):
            return f'unpaired Reader assets in {sig}'
        active = set()
        for page in (n for n in names if n.endswith('.html')):
            chosen = links[page, 'meta@guide-reader-resource']
            if (len(chosen) != 1 or chosen[0] not in shells
                    or links[page, 'meta@guide-search-resource'] != [search]):
                return f'mixed Reader release at {page}'
            active.add(chosen[0])
        if len(active) > 1:
            return f'mixed active Reader bundles in {sig}'
    return None


def digest(data, algorithm='sha256'):
    return hashlib.new(algorithm, data).hexdigest()


def read_worker_literals(text):
    # Adapter for this Worker. If the registry format changes, update this
    # decoder together with seal.py and retain the behavior tests.
    marker = 'export default createMediaRangeWorker('
    if text.count(marker) != 1:
        raise ValueError('Expected one createMediaRangeWorker default export')
    tail = text.split(marker, 1)[1].lstrip()
    decoder = json.JSONDecoder(object_pairs_hook=strict_json.unique_keys, parse_constant=strict_json.invalid_constant)
    resources, end = decoder.raw_decode(tail)
    tail = tail[end:].lstrip()
    if not tail.startswith(','):
        raise ValueError('Worker resource literal is not followed by policy')
    policy, end = decoder.raw_decode(tail[1:].lstrip())
    suffix = tail[1:].lstrip()[end:].strip()
    if suffix not in (');', ')'):
        raise ValueError('Unsupported text after Worker policy JSON literal')
    if not isinstance(resources, dict) or not isinstance(policy, dict):
        raise ValueError('Worker arguments must be JSON objects')
    return resources, policy


def parse_headers(text):
    blocks, removals, current = {}, {}, None
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        if not line[0].isspace():
            current = line.strip()
            if current in blocks:
                raise ValueError('Repeated _headers block at line ' + str(number))
            blocks[current], removals[current] = {}, []
        elif current is None:
            raise ValueError('Header without a path at line ' + str(number))
        elif line.strip().startswith('!'):
            removals[current].append(line.strip()[1:].strip().lower())
        else:
            name, value = line.strip().split(':', 1)
            name = name.lower()
            if name in blocks[current]:
                raise ValueError('Repeated header name at line ' + str(number))
            blocks[current][name] = value.strip()
    return blocks, removals


def graph_alias_headers(path, origin, entity_ids, blocks, removals):
    """Subject IRIs describe themselves. Former document URLs serve the canonical graph."""
    canonical = '/graph.jsonld'
    headers = blocks.get(path, {})
    link = headers.get('link', '')
    if (headers.get('content-type', '').split(';')[0] != 'application/ld+json'
            or headers.get('access-control-allow-origin') != '*'
            or f'<{origin}{canonical}>; rel=canonical' not in link):
        return False
    if origin + path in entity_ids:
        return f'<{origin}{path}>; rel=about' in link
    return (headers == blocks.get(canonical) and removals.get(path) == removals.get(canonical)
            and f'<{origin}{path}>; rel=about' not in link)


def run(root, origin):
    root = root.resolve()
    origin = origin.rstrip('/')
    hostname = urlsplit(origin).hostname
    hosts = {hostname, hostname[4:] if hostname.startswith('www.') else 'www.' + hostname}
    errors, notes = [], []
    files = {p.relative_to(root).as_posix(): p for p in root.rglob('*') if p.is_file()}
    unsafe = [name for name, p in files.items() if p.is_symlink() or not p.resolve().is_relative_to(root)]
    if unsafe:
        raise ValueError('Symlink/outside-root files are not accepted: ' + repr(unsafe))
    cache = {}

    def content(name):
        if name not in cache:
            cache[name] = files[name].read_bytes()
        return cache[name]

    manifest_raw = content('integrity-manifest.json')
    manifest = strict_json.loads(manifest_raw)
    entries = manifest['files']
    if manifest.get('algorithm') != 'sha256' or not isinstance(entries, dict):
        raise ValueError('Unsupported integrity manifest format')
    expected = {'integrity-manifest.json'}
    for path, info in entries.items():
        relative = PurePosixPath(path.lstrip('/'))
        if not path.startswith('/') or '..' in relative.parts or not relative.parts:
            errors.append({'check': 'manifest', 'path': path, 'error': 'unsafe path'})
            continue
        name = relative.as_posix()
        expected.add(name)
        if name not in files:
            errors.append({'check': 'manifest', 'path': path, 'error': 'missing file'})
        elif len(content(name)) != info['bytes'] or digest(content(name)) != info['sha256']:
            errors.append({'check': 'manifest', 'path': path, 'error': 'size or SHA-256 differs'})
    for name in sorted(set(files) - expected):
        errors.append({'check': 'manifest', 'path': name, 'error': 'unexpected file'})

    redirect_rules, unsupported_redirects = {}, []
    for line in content('_redirects').decode().splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        parts = line.split()
        if len(parts) != 3 or not parts[0].startswith('/') or '*' in parts[0] or ':' in parts[0]:
            unsupported_redirects.append(line)
            continue
        source, target, status = parts
        if source in redirect_rules:
            errors.append({'check': 'redirects', 'path': source, 'error': 'duplicate exact rule'})
        redirect_rules[source] = {'target': target, 'status': status}
    if unsupported_redirects:
        notes.append({'check': 'redirects', 'note': 'Rules not modeled by this exact-rule checker',
                      'rules': unsupported_redirects})

    def resolve(url, base=None, seen=None):
        parsed = urlsplit(urljoin(base or origin + '/', url))
        if parsed.scheme not in ('http', 'https'):
            return {'kind': 'non-http', 'scheme': parsed.scheme}
        if parsed.hostname not in hosts:
            return {'kind': 'external', 'host': parsed.hostname, 'url': parsed.geturl()}
        path = unquote(parsed.path or '/')
        seen = seen or set()
        if path in seen:
            return {'kind': 'missing', 'path': path, 'reason': 'redirect cycle'}
        if path in redirect_rules:
            rule = redirect_rules[path]
            result = resolve(rule['target'], origin + path, seen | {path})
            result = dict(result)
            result['via'] = [{'path': path, **rule}] + result.get('via', [])
            return result
        rel = path.lstrip('/')
        candidates = ['index.html'] if not rel else [rel]
        if rel:
            candidates += [rel.rstrip('/') + '/index.html']
            if not rel.endswith('/'):
                candidates += [rel + '.html']
        for name in candidates:
            if name in files:
                return {'kind': 'file', 'path': path, 'file': name}
        return {'kind': 'missing', 'path': path, 'reason': 'no file, clean HTML path, or exact redirect'}

    documents = []
    references = []
    signatures = defaultdict(list)
    for name in sorted(n for n in files if n.endswith('.html')):
        doc = Document(name, origin + ('/' if name == 'index.html' else '/' + name))
        doc.feed(content(name).decode('utf-8'))
        documents.append(doc)
        references.extend(doc.references)
        for sig in doc.signatures:
            signatures[sig].append(name)
    json_asset_count = 0
    for name in sorted(n for n in files if n.startswith('assets/') and n.endswith('.json')):
        data = strict_json.loads(content(name))
        if Path(name).name.startswith('guide-search.'):
            if data.get('schemaVersion') == 2:
                data = decode_search(data)
            elif data.get('schemaVersion') != 1:
                raise ValueError('Unsupported Reader search schema: ' + name)
        json_asset_count += 1
        if data.get('sourceSignature'):
            signatures[data['sourceSignature']].append(name)
        if data.get('metadataPath'):
            references.append({'source': name, 'url': data['metadataPath'], 'base': origin + '/',
                               'category': 'resource', 'attribute': 'metadataPath', 'relation': ''})
        if isinstance(data.get('html'), str):
            doc = Document(name + '#html', origin + '/')
            doc.feed(data['html'])
            documents.append(doc)
            references.extend(doc.references)
        for row in data.get('records', []):
            if row.get('href'):
                references.append({'source': name, 'url': row['href'], 'base': origin + '/',
                                   'category': 'navigation', 'attribute': 'record.href', 'relation': ''})
        for url in data.get('anchors', {}).values():
            references.append({'source': name, 'url': url, 'base': origin + '/',
                               'category': 'navigation', 'attribute': 'anchor', 'relation': ''})
    for doc in documents:
        error = doc.reader_error()
        if error:
            errors.append({'check': 'reader-signatures', 'path': doc.label, 'error': error})
    release_error = reader_release_error(signatures, documents, references)
    if release_error:
        errors.append({'check': 'reader-signatures', 'error': release_error, 'groups': dict(signatures)})

    for name in sorted(n for n in files if n.endswith('.css')):
        for match in re.finditer(r'url\(\s*([\'\"]?)(.*?)\1\s*\)', content(name).decode(), re.S):
            references.append({'source': name, 'url': match.group(2), 'base': origin + '/' + name,
                               'category': 'resource', 'attribute': 'css:url', 'relation': ''})
    webmanifest = strict_json.loads(content('site.webmanifest'))

    def webmanifest_refs(value, key=''):
        if isinstance(value, dict):
            for k, v in value.items():
                webmanifest_refs(v, k)
        elif isinstance(value, list):
            for v in value:
                webmanifest_refs(v, key)
        elif isinstance(value, str) and key in ('src', 'url', 'start_url'):
            references.append({'source': 'site.webmanifest', 'url': value, 'base': origin + '/',
                               'category': 'resource' if key == 'src' else 'navigation',
                               'attribute': key, 'relation': ''})
    webmanifest_refs(webmanifest)

    # Entity identifiers may denote graph nodes without being HTML/resource URLs.
    graph = strict_json.loads(content('graph.jsonld'))
    nodes = graph.get('@graph', []) if isinstance(graph, dict) else graph
    entity_ids = {n.get('@id'): n for n in nodes if isinstance(n, dict) and n.get('@id')}
    categories = Counter()
    targets = defaultdict(set)
    external = defaultdict(lambda: defaultdict(set))
    aliases, entity_only, missing = {}, {}, {}
    for ref in references:
        result = resolve(ref['url'], ref['base'])
        kind, category = result['kind'], ref['category']
        categories[category + ':' + kind] += 1
        if kind == 'file':
            targets[category].add(result['file'])
            for rule in result.get('via', []):
                aliases[rule['path']] = rule
        elif kind == 'external':
            external[category][result['host']].add(result['url'])
        elif kind == 'missing':
            full = urljoin(ref['base'], ref['url'])
            if category == 'metadata' and ref.get('relation') == 'about' and full in entity_ids:
                node = entity_ids[full]
                entity_only[full] = {'id': full, 'type': node.get('@type'),
                                    'page_url': node.get('url'), 'content_url': node.get('contentUrl'),
                                    'note': 'Declared graph identifier; no local file or exact alias. Not a fetched page asset.'}
            else:
                key = (category, result['path'])
                if key not in missing:
                    missing[key] = {'category': category, 'path': result['path'], 'examples': [], 'count': 0}
                missing[key]['count'] += 1
                if len(missing[key]['examples']) < 3:
                    missing[key]['examples'].append({'source': ref['source'], 'attribute': ref['attribute'], 'url': ref['url']})
    for entity in entity_only.values():
        errors.append({'check': 'link-about', 'path': entity['id'],
                       'error': 'About URL lacks a local representation'})
    for row in missing.values():
        errors.append({'check': 'reference-closure', **row})

    sri_count, sri_targets, sri_errors = 0, set(), []
    for doc in documents:
        for row in doc.integrity:
            sri_count += 1
            result = resolve(row['url'], row['base'])
            if result['kind'] != 'file':
                sri_errors.append({**row, 'error': 'SRI target cannot be checked locally'})
                continue
            name = result['file']
            sri_targets.add(name)
            tokens = []
            for token in row['integrity'].split():
                match = re.fullmatch(r'(sha256|sha384|sha512)-([^?]+)(?:\?.*)?', token)
                if match:
                    tokens.append(match.groups())
            if not tokens:
                sri_errors.append({**row, 'error': 'no supported SRI hash'})
                continue
            strongest = max(int(a[3:]) for a, _ in tokens)
            matches = [base64.b64encode(hashlib.new(a, content(name)).digest()).decode() == value
                       for a, value in tokens if int(a[3:]) == strongest]
            if not any(matches):
                sri_errors.append({**row, 'error': 'strongest supported SRI hash differs'})
    errors.extend({'check': 'sri', **row} for row in sri_errors)

    fingerprinted = []
    for name in sorted(files):
        match = re.fullmatch(r'assets/(?:[^/]+\.([0-9a-f]{12})\.(?:json|css|js)|encoded/[^/]+\.([0-9a-f]{12})\.bin)', name)
        if match:
            valid = digest(content(name)).startswith(match.group(1) or match.group(2))
            fingerprinted.append({'path': name, 'valid': valid})
            if not valid:
                errors.append({'check': 'asset-filename-hash', 'path': name, 'error': 'SHA-256 prefix differs'})

    worker, policy = read_worker_literals(content('_worker.js').decode())
    encoded = []
    try:
        encoded = validate_bindings(worker, lambda path: content(path.lstrip('/')))
    except (ValueError, KeyError, FileNotFoundError) as error:
        errors.append({'check': 'encoded-variants', 'error': str(error)})
    fixed, runtime = [], []
    for path, entry in worker.items():
        name = path.lstrip('/')
        if name not in files:
            errors.append({'check': 'worker-registry', 'path': path, 'error': 'registered file missing'})
            continue
        if entry.get('runtimeIdentity'):
            runtime.append(path)
            if 'sha256' in entry or 'bytes' in entry:
                errors.append({'check': 'worker-registry', 'path': path, 'error': 'runtime identity also has fixed identity'})
        else:
            valid = len(content(name)) == entry.get('bytes') and digest(content(name)) == entry.get('sha256')
            fixed.append({'path': path, 'valid': valid})
            if not valid:
                errors.append({'check': 'worker-registry', 'path': path, 'error': 'sealed size/hash differs'})
    if '/integrity-manifest.json' not in runtime:
        errors.append({'check': 'worker-registry', 'error': 'manifest must not participate in a fixed-hash cycle'})

    blocks, removals = parse_headers(content('_headers').decode())
    for path in ('/404', '/404.html'):
        if 'noindex' not in blocks.get(path, {}).get('x-robots-tag', '').lower():
            errors.append({'check': 'error-page', 'path': path, 'error': 'missing noindex'})
    normalize = lambda d: {k.lower(): v for k, v in d.items()}
    global_match = normalize(policy.get('headers', {})) == blocks.get('/*', {})
    if not global_match:
        errors.append({'check': 'worker-headers', 'error': 'embedded global policy differs from _headers /*'})
    expected_path_headers = {p: blocks[p] for p in worker if p in blocks}
    observed_path_headers = {p: normalize(h) for p, h in policy.get('pathHeaders', {}).items()}
    path_match = expected_path_headers == observed_path_headers
    if not path_match:
        errors.append({'check': 'worker-headers', 'error': 'embedded exact-path policies differ',
                       'paths': sorted(p for p in set(expected_path_headers) | set(observed_path_headers)
                                       if expected_path_headers.get(p) != observed_path_headers.get(p))})

    routes = strict_json.loads(content('_routes.json'))
    html_paths = policy.get('htmlPaths', [])
    route_errors = []
    for path, rule in redirect_rules.items():
        if rule['target'] != '/graph.jsonld':
            continue
        if rule['status'] != '200' or not graph_alias_headers(path, origin, entity_ids, blocks, removals):
            errors.append({'check': 'graph-alias', 'path': path, 'error': 'wrong graph headers or status'})
    for path in sorted(set(worker) | set(html_paths)):
        if not any(fnmatch.fnmatchcase(path, pattern) for pattern in routes['include']) or any(
                fnmatch.fnmatchcase(path, pattern) for pattern in routes.get('exclude', [])):
            route_errors.append({'path': path, 'error': 'Worker path not covered by _routes.json'})
    for path in html_paths:
        result = resolve(path)
        if result['kind'] != 'file' or not result.get('file', '').endswith('.html'):
            route_errors.append({'path': path, 'error': 'HTML route lacks local HTML file'})
    errors.extend({'check': 'worker-routes', **row} for row in route_errors)

    return {
        'status': 'PASS' if not errors else 'FAIL',
        'checked_at_utc': datetime.now(timezone.utc).isoformat(),
        'dist_path': str(root), 'origin': origin,
        'scope': 'Local static dependency and byte-consistency checks only. No live requests, browser execution, Worker execution, build, or publication.',
        'manifest': {'sha256': digest(manifest_raw), 'entries': len(entries), 'files': len(files),
                     'bytes': sum(len(content(name)) for name in files)},
        'references': {'html_files': sum(n.endswith('.html') for n in files),
                       'embedded_html_documents': sum('#html' in doc.label for doc in documents),
                       'guide_json_assets': json_asset_count, 'occurrences_by_category': dict(categories),
                       'unique_local_files_by_category': {k: len(v) for k, v in sorted(targets.items())},
                       'runtime_resource_files': sorted(targets['resource']),
                       'missing_targets': list(missing.values()),
                       'exact_aliases_used': list(aliases.values()),
                       'declared_entity_identifiers_without_local_documents': list(entity_only.values()),
                       'external_hosts_by_category': {k: {host: len(urls) for host, urls in sorted(v.items())}
                                                      for k, v in sorted(external.items())}},
        'sri': {'declarations_checked': sri_count, 'targets': sorted(sri_targets), 'errors': sri_errors},
        'asset_filename_hashes': fingerprinted,
        'reader_signatures': {'groups': {k: len(v) for k, v in signatures.items()}},
        'worker': {'registered_paths': len(worker), 'fixed_entries_checked': len(fixed),
                   'encoded_variants_checked': encoded,
                   'fixed_entry_mismatches': [r for r in fixed if not r['valid']],
                   'runtime_identity_paths': runtime, 'html_paths': len(html_paths),
                   'explicit_bindings': sorted(set(re.findall(r'\benv\.([A-Za-z_$][\w$]*)', content('_worker.js').decode()))),
                   'global_header_count': len(policy.get('headers', {})), 'global_headers_match': global_match,
                   'exact_path_header_count': len(observed_path_headers), 'exact_path_headers_match': path_match,
                   'route_errors': route_errors},
        'notes': notes,
        'limitations': [
            'No claim of live HTTP status, redirects, conditional or range behavior, browser rendering, search functionality, or provider settings validation.',
            'Reference closure covers authored HTML resource/navigation declarations, embedded guide HTML, guide metadataPath/search paths, CSS url() and webmanifest links. Arbitrarily computed JavaScript URLs are not evaluated.',
            'Clean .html paths and exact _redirects are modeled for file existence. This is not a complete Cloudflare routing emulator.',
            'URL fragments and semantic quality are not validated. Graph @id references are kept distinct from fetched assets.',
            'Header parity covers embedded global and exact-path maps; wildcard/hostname rule execution and removal semantics require provider/runtime testing.',
            'External navigation, citations, social profiles and metadata targets are inventoried but are not downloaded or tested.'
        ],
        'errors': errors
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dist', nargs='?', default='dist')
    parser.add_argument('--origin', default='https://www.ghezelbaash.ir')
    parser.add_argument('--output', help='Optional full report outside dist; stdout contains a summary')
    args = parser.parse_args()
    root = Path(args.dist).resolve()
    if args.output and Path(args.output).resolve().is_relative_to(root):
        parser.error('--output must be outside dist to keep the payload unchanged')
    try:
        report = run(root, args.origin)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        report = {'status': 'FAIL', 'error': type(exc).__name__ + ': ' + str(exc)}
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        Path(args.output).write_text(rendered, encoding='utf-8')
    if 'references' in report:
        refs = report['references']
        summary = {
            'status': report['status'], 'checked_at_utc': report['checked_at_utc'],
            'scope': report['scope'], 'manifest': report['manifest'],
            'html_files': refs['html_files'],
            'embedded_html_documents': refs['embedded_html_documents'],
            'local_resource_declarations': refs['occurrences_by_category'].get('resource:file', 0),
            'unique_local_resource_files': refs['unique_local_files_by_category'].get('resource', 0),
            'missing_reference_targets': refs['missing_targets'],
            'sri_declarations_checked': report['sri']['declarations_checked'],
            'hashed_asset_filenames_checked': len(report['asset_filename_hashes']),
            'worker': report['worker'],
            'non_document_entity_identifiers': refs['declared_entity_identifiers_without_local_documents'],
            'external_runtime_resource_hosts': refs['external_hosts_by_category'].get('resource', {}),
            'notes': report['notes'], 'errors': report['errors']
        }
        if args.output:
            summary['full_report'] = str(Path(args.output).resolve())
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(rendered, end='')
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
