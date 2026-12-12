"""Offline evidence for the current Pages + dist layout. No historical quotas.

Report crawl-window and routing observations for review. These values are not
an indexing prediction, an edge simulator or permanent thresholds. Documents
and assets are read from this checkout. Unsupported rule formats are listed.
"""
from collections import Counter
from functools import cache
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit
import argparse
import gzip
import json
import re

from lxml import html

if __package__:
    from .pages import ORIGIN, as_list, load_page, route
    from .check_dist_dependencies import read_worker_literals
else:
    from pages import ORIGIN, as_list, load_page, route
    from check_dist_dependencies import read_worker_literals


def window(data, size):
    doc = html.document_fromstring(data[:size].decode('utf-8', errors='ignore'))
    return {field: len(doc.xpath(query)) for field, query in [
        ('h1', '//body//h1'), ('h2', '//body//h2'), ('h3','//body//h3'),
        ('paragraphs','//body//p'), ('links', '//body//a[@href]'),
        ('videos','//body//video'), ('external_scripts', '//script[@src]')]}


def measure(root):
    payload = (root / 'index.html').read_bytes()
    first = re.search(br'<h1(?:\s|>)', payload, re.I)
    routes = json.loads((root / '_routes.json').read_bytes())
    headers = (root / '_headers').read_text(encoding='utf-8').splitlines()
    raw = (root / '_redirects').read_text(encoding='utf-8').splitlines()
    public = {}
    for file in root.rglob('*'):
        if not file.is_file() or file.name in ('_worker.js','_routes.json','_redirects','_headers'):
            continue
        path = file.relative_to(root)
        public[route(path) if path.suffix == '.html' else '/' + path.as_posix()] = file
    worker, policy = read_worker_literals((root / '_worker.js').read_text(encoding='utf-8'))
    registered = set(worker) | set(policy.get('htmlPaths', []))

    def hit(path, patterns):
        return any(path.startswith(rule[:-1]) if rule.endswith('*') else path == rule for rule in patterns)

    def invokes(path):
        return hit(path, routes['include']) and not hit(path, routes.get('exclude', []))

    exact, skipped = {}, []
    for line in raw:
        row = line.split()
        if not row or row[0].startswith('#'):
            continue
        if len(row) != 3 or not row[0].startswith('/') or re.search(r'[:*]',row[0]):
            skipped.append(line)
            continue
        exact[unquote(row[0])] = (row[1], row[2])

    @cache
    def ids(file):
        return set(load_page(file).xpath('//@id'))

    def unresolved(address):
        url = urlsplit(urljoin(ORIGIN+'/', address))
        fragment, seen = url.fragment, set()
        while url.netloc == urlsplit(ORIGIN).netloc:
            path = unquote(url.path or '/')
            if path in seen:
                return 'cycle'
            if path in exact:
                seen.add(path)
                url = urlsplit(urljoin(url.geturl(), exact[path][0]))
                fragment = url.fragment or fragment
                continue
            if path not in public:
                return 'path'
            file = public[path]
            if file.suffix == '.html' and fragment and unquote(fragment) not in ids(file):
                return 'anchor'
            return None

    links = []
    nodes = json.loads((root / 'graph.jsonld').read_bytes())['@graph']
    for node in nodes:
        for key in ('url','contentUrl','thumbnailUrl','embedUrl'):
            for value in as_list(node.get(key, [])):
                if isinstance(value, dict):
                    value = value.get('@id') or value.get('@value')
                if isinstance(value, str) and urlsplit(urljoin(ORIGIN+'/', value)).netloc == urlsplit(ORIGIN).netloc:
                    links.append(value)
    return {
        'uncompressed_home_bytes':len(payload),
        'gzip9_home_bytes':len(gzip.compress(payload, compresslevel=9, mtime=0)),
        'first_h1_offset':first.start() if first else None,
        'windows':{str(size):window(payload,size) for size in (2_000_000,2_097_152,len(payload))},
        'pages':{
            'public_files':len(public), 'largest_asset_bytes':max(f.stat().st_size for f in public.values()),
            'headers_rules':sum(bool(s) and not s[0].isspace() and not s.startswith('#') for s in headers),
            'max_header_line':max(map(len, headers),default=0),
            'redirect_rules':dict(Counter(row[1] for row in exact.values())),
            'unmodeled_redirects':skipped, 'max_redirect_line':max(map(len,raw),default=0),
            'unresolved_redirects':sorted(source for source,(target,_) in exact.items() if unresolved(target)),
            'invocation_rules':len(routes['include'])+len(routes.get('exclude',[])),
            'longest_invocation_rule':max(map(len, routes['include']+routes.get('exclude',[])),default=0),
            'known_worker_paths':len(registered), 'uncovered_worker_paths':sorted(p for p in registered if not invokes(p)),
            'extra_public_paths_through_worker':sorted(p for p in public.keys()-registered if invokes(p)),
            'native_rules_matching_worker':sorted(p for p in exact if invokes(p))
        },
        'graph_local_url_occurrences':len(links),
        'unresolved_graph_urls':sorted({link for link in links if unresolved(link)})
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dist', nargs='?', default=Path('dist'), type=Path)
    print(json.dumps(measure(parser.parse_args().dist), indent=2, ensure_ascii=False))
