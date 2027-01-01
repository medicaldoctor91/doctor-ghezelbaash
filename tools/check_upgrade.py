"""Compare distributions in strict or mixed mode and require evidence on shared URLs."""
import argparse
import json
from pathlib import Path

if __package__:
    from . import strict_json
    from . import pages, claim_edges, page_identity, semantic_changes
else:
    import strict_json
    import pages, claim_edges, page_identity, semantic_changes

require = pages.require


def check_bytes(label, size, headers):
    require(0 <= headers < 2_000_000, 'Invalid header allowance')
    # Googlebot counts the uncompressed HTML and response headers per URL.
    # A caller may supply the measured response overhead or a larger stress case.
    # Keep the separate pre-existing reserve for linked data files.
    overhead = headers if label.endswith('.html') else max(50_000, headers)
    remaining = 2_000_000 - overhead - size
    require(size > 0 and remaining >= 0, f'Body budget {label}, remaining={remaining}')
    return remaining


def search_data(root):
    doc = pages.load_page(root / 'index.html')
    href, = set(doc.xpath('//meta[@name="guide-search-resource"]/@content'))
    raw = pages.local_json(root, href)
    if raw.get('schemaVersion') == 2:
        raw = pages.decode_search(raw)
    return raw


def search_rows(data):
    rows = {row['id']: row for row in data['records']}
    require(len(rows) == len(data['records']), 'Duplicate search record id')
    return rows


def preserve_search(before, after):
    lost = [key for key, value in before.items() if after.get(key) != value]
    require(not lost, f'Lost or changed search results: {lost[:4]}')


ROLES = claim_edges.ROLES


def answer_edges(doc, url):
    return claim_edges.project(doc, url)[2:4]


def role_bindings(doc, url):
    return claim_edges.project(doc, url)[0]


def preserve_roles(before, after, url):
    missing = before - after
    require(not missing, f'Lost role on {url}: {sorted(missing)[:3]}')


def collect(root, public, *, context=None):
    edges, roles, owners, exact = set(), {}, {}, set()
    identities = {}
    for f in sorted(root.rglob('*.html')):
        url = pages.ORIGIN + pages.route(f.relative_to(root))
        doc = pages.load_page(f)
        triples = list(claim_edges.statements(doc, url, context=context))
        bindings, supporting, ld, md, raw = claim_edges.project(doc, url, triples=triples)
        if url in public:
            require(url not in roles, f'Duplicate page: {url}')
            identities[url] = page_identity.inspect(doc, url, triples=triples)
            roles[url] = bindings | supporting
            exact.update(raw)
            for _, subject, role, _ in bindings:
                if role == 'pageURL':
                    require(owners.setdefault(subject, url) == url, f'Shared page id: {subject}')
        require(ld == md, f'Answer edges disagree: {url} {sorted(ld ^ md)[:2]}')
        edges.update(ld)
    require(roles.keys() == public, 'Missing page in comparison')
    return edges, roles, exact, identities


def review_sets(root):
    def pairs(file):
        rows = strict_json.loads((root / file).read_bytes())['records']
        result = {(x['questionId'], x['answerId']) for x in rows}
        require(len(result) == len(rows), f'Duplicate answer bindings in {file}')
        return result
    return pairs('fact-map.json'), pairs('editorial-answer-map.json')


def check(root, previous, headers=4096, *, mixed=False):
    require(root.resolve() != previous.resolve(), 'Use an independent reference directory')
    public, prior = pages.sitemap(root), pages.sitemap(previous)
    if not mixed:
        require(public == prior, 'Sitemap changed during a representation-only upgrade')
    margins = {}
    for f in [*sorted(root.rglob('*.html')), root/'graph.jsonld', root/'graph.compact.jsonld']:
        key = f.relative_to(root).as_posix()
        if key.endswith('.html') and pages.ORIGIN + pages.route(f.relative_to(root)) not in public:
            continue
        margins[key] = check_bytes(key, f.stat().st_size, headers)
    require(len(margins) == len(public)+2, 'Missing crawl target')
    context = claim_edges.previous_context(previous)
    before, old_roles, old_exact, old_pages = collect(previous, prior, context=context)
    now, new_roles, exact, new_pages = collect(root, public)
    retest = page_identity.compare(old_pages, new_pages, mixed=mixed)
    shared = public & prior
    changes = semantic_changes.check(previous, root, {k: old_roles[k] for k in shared},
                                     {k: new_roles[k] for k in shared})
    approved, pending = review_sets(root)
    require(not (approved & pending), 'Conflicting editorial scopes')
    require({(q, a) for _, q, a in now} == approved | pending, 'Missing or untracked answer')
    old = search_data(previous)
    old_search = search_rows(old)
    if not mixed:
        require(before == now, f'Answer locations or pairs changed: {sorted(before ^ now)[:2]}')
        require((approved, pending) == review_sets(previous), 'Editorial scope changed')
        new = search_data(root)
        preserve_search(old_search, search_rows(new))
        preserve_search(old['anchors'], new['anchors'])
        require(old['identity'] == new['identity'], 'Search identity changed')
    counts = {fmt: sum(1 for page in new_roles.values() for kind, _, key, _ in page
                       if kind == fmt and key in ROLES) for fmt in ('ld', 'md')}
    grouped = {(s, claim_edges.schema_key(p), o) for s, p, o in exact}
    return dict(urls=len(public), shared_urls=len(shared), bodies=len(margins),
                added_urls=sorted(public - prior), removed_urls=sorted(prior - public),
                minimum_margin=min(margins.values()), named_roles=counts,
                distinct_rdf_roles=len(exact), distinct_grouped_roles=len(grouped),
                strict_rdf_added=len(exact - old_exact), strict_rdf_removed=len(old_exact - exact),
                context_changed=context is not None,
                page_identity=page_identity.summary(new_pages), physician_url_retest=retest,
                semantic_changes=changes, reference_search_results=len(old_search),
                answer_bindings=len(now), attested=len(approved), pending=len(pending))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('dist', type=Path)
    p.add_argument('--previous', type=Path, required=True)
    p.add_argument('--headers', type=int, default=4096, help='HTTP response overhead per HTML document')
    p.add_argument('--mixed', action='store_true',
                   help='Allow editorial and URL changes, compare attributions on shared routes.')
    args = p.parse_args()
    print(json.dumps(check(args.dist, args.previous, args.headers, mixed=args.mixed), indent=2))
