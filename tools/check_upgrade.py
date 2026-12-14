"""Opt-in checks for a representation-only edit with unchanged URLs and editorial scope."""
import argparse
import json
from pathlib import Path

if __package__:
    from . import strict_json
    from . import pages, microdata
else:
    import strict_json
    import pages, microdata

require = pages.require


def check_bytes(label, size, headers):
    require(0 <= headers < 2_000_000, 'Invalid header allowance')
    # A project margin for this upgrade. It is not an HTTP header measurement.
    remaining = 2_000_000 - max(50_000, headers) - size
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


def answer_edges(doc, url):
    _, named = pages.collect_nodes(pages.active_documents(doc), url)
    ld, md = set(), set()
    for qid, question in named.items():
        if 'Question' in pages.types(question):
            for ref in pages.as_list(question.get('acceptedAnswer', [])):
                require(isinstance(ref, dict) and ref.get('@id'), f'Unresolved answer at {qid}')
                ld.add((url, qid, ref['@id']))
    ids = {el.get('id'): el for el in doc.xpath('//*[@id]')}
    for scope in doc.xpath('//*[@itemscope and @itemid and not(ancestor::template or ancestor::noscript)]'):
        for key, element in microdata.properties(scope, ids):
            if key == 'acceptedAnswer':
                md.add((url, microdata.value(scope, url), microdata.value(element, url)))
    return ld, md


# Preserve named roles inside each format where already published. This
# does not require copying new properties from one format into the other.
ROLES = {'provider', 'offeredBy', 'mainEntity', 'author', 'publisher', 'reviewedBy',
         'practicesAt', 'owner', 'owns', 'founder', 'workLocation', 'creator'}


def role_bindings(doc, url):
    result = set()
    _, named = pages.collect_nodes(pages.active_documents(doc), url)
    for subject, node in named.items():
        if (any(t.endswith('Page') for t in pages.types(node)) and
                any(pages.address(v, url) == url for v in pages.as_list(node.get('url', subject)))):
            result.add(('ld', subject, 'pageURL', url))
        for key, values in node.items():
            role = key.removeprefix('https://schema.org/').removeprefix('schema:')
            if role in ROLES:
                for item in pages.as_list(values):
                    if isinstance(item, dict) and item.get('@id'):
                        result.add(('ld', subject, role, item['@id']))
    ids = {e.get('id'): e for e in doc.xpath('//*[@id]')}
    for scope in doc.xpath('//*[@itemscope and @itemid and not(ancestor::template or ancestor::noscript)]'):
        for key, element in microdata.properties(scope, ids):
            if key in ROLES and 'itemscope' in element.attrib:
                result.add(('md', microdata.value(scope, url), key, microdata.value(element, url)))
    return result


def preserve_roles(before, after, url):
    missing = before - after
    require(not missing, f'Lost role on {url}: {sorted(missing)[:3]}')


def collect(root, public):
    edges, roles, owners = set(), {}, {}
    for f in sorted(root.rglob('*.html')):
        url = pages.ORIGIN + pages.route(f.relative_to(root))
        doc = pages.load_page(f)
        if url in public:
            roles[url] = role_bindings(doc, url)
            for _, subject, role, _ in roles[url]:
                if role == 'pageURL':
                    require(owners.setdefault(subject, url) == url, f'Shared page id: {subject}')
        ld, md = answer_edges(doc, url)
        require(ld == md, f'Answer edges disagree: {url} {sorted(ld ^ md)[:2]}')
        edges.update(ld)
    return edges, roles


def review_sets(root):
    def pairs(file):
        rows = strict_json.loads((root / file).read_bytes())['records']
        result = {(x['questionId'], x['answerId']) for x in rows}
        require(len(result) == len(rows), f'Duplicate answer bindings in {file}')
        return result
    return pairs('fact-map.json'), pairs('editorial-answer-map.json')


def check(root, previous, headers=50_000):
    require(root.resolve() != previous.resolve(), 'Use an independent reference directory')
    public = pages.sitemap(root)
    require(public == pages.sitemap(previous), 'Sitemap changed during a representation-only upgrade')
    margins = {}
    for f in [*sorted(root.rglob('*.html')), root/'graph.jsonld', root/'graph.compact.jsonld']:
        key = f.relative_to(root).as_posix()
        if key.endswith('.html') and pages.ORIGIN + pages.route(f.relative_to(root)) not in public:
            continue
        margins[key] = check_bytes(key, f.stat().st_size, headers)
    require(len(margins) == len(public)+2, 'Missing crawl target')
    old, new = search_data(previous), search_data(root)
    old_search = search_rows(old)
    preserve_search(old_search, search_rows(new))
    preserve_search(old['anchors'], new['anchors'])
    require(old['identity'] == new['identity'], 'Search identity changed')
    before, old_roles = collect(previous, public)
    now, new_roles = collect(root, public)
    require(old_roles.keys() == new_roles.keys() == public, 'Missing page in comparison')
    for url in sorted(public):
        preserve_roles(old_roles[url], new_roles[url], url)
    require(before == now, f'Answer locations or pairs changed: {sorted(before ^ now)[:2]}')
    approved, pending = review_sets(root)
    require((approved, pending) == review_sets(previous), 'Editorial scope changed')
    require(not (approved & pending), 'Conflicting editorial scopes')
    require({(q, a) for _, q, a in now} == approved | pending, 'Missing or untracked answer')
    return dict(urls=len(public), bodies=len(margins), minimum_margin=min(margins.values()),
                protected_roles=sum(map(len, old_roles.values())),
                reference_search_results=len(old_search), answer_bindings=len(now),
                attested=len(approved), pending=len(pending))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('dist', type=Path)
    p.add_argument('--previous', type=Path, required=True)
    p.add_argument('--headers', type=int, default=50_000)
    args = p.parse_args()
    print(json.dumps(check(args.dist, args.previous, args.headers), indent=2))
