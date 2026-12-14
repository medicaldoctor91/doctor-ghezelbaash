"""Check physician URL bindings and page-owned breadcrumb trails offline."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from pathlib import Path
from urllib.parse import urljoin

if __package__:
    from . import claim_edges as edges, microdata, pages, relationships
else:
    import claim_edges as edges, microdata, pages, relationships

HOME = pages.ORIGIN + '/'
require = pages.require


@dataclass(frozen=True)
class Identity:
    ld_kind: str | None
    md_link: bool
    object_url: bool
    trails: frozenset


def physician_url(doc, url, triples):
    """Keep the current split representation and allow a move to an LD IRI."""
    ld = set()
    defines_doctor = False
    for subject, predicate, kind, value, lexical in triples:
        if subject != pages.DOCTOR:
            continue
        if predicate == edges.RDF_TYPE and edges.schema_key(lexical) in {'Person', 'IndividualPhysician'}:
            defines_doctor = True
        if edges.schema_key(predicate) == 'url':
            if kind == 'literal':
                _, language, datatype = json.loads(value)
                require(language is None and datatype == 'http://www.w3.org/2001/XMLSchema#string',
                        f'Unexpected physician URL literal type on {url}')
            ld.add((kind, lexical))

    linked = False
    for _, subject, props in edges.microdata_scopes(doc, url):
        if subject != pages.DOCTOR:
            continue
        for prop, element in props:
            if (edges.schema_key(prop) or prop) != 'url':
                continue
            require(microdata.is_link(element) and microdata.value(element, url) == HOME,
                    f'Invalid physician Microdata URL on {url}')
            linked = True

    if not (defines_doctor or ld or linked):
        return None, False
    # A lexical match alone would also accept a conflicting second value kind.
    require(ld == {('IRI', HOME)} or ld == {('literal', HOME)},
            f'Missing, mixed or conflicting physician JSON-LD URL on {url}')
    kind, _ = next(iter(ld))
    require(kind == 'IRI' or linked, f'Lost physician URL IRI on {url}')
    return kind, linked


def breadcrumb_trails(url, triples):
    """Compare paths by destination and position, independent of blank node IDs."""
    types = defaultdict(set)
    fields = defaultdict(lambda: defaultdict(set))
    for subject, predicate, kind, value, lexical in triples:
        if predicate == edges.RDF_TYPE and kind == 'IRI':
            types[subject].add(edges.schema_key(value) or value)
        key = edges.schema_key(predicate)
        if key in {'url', 'breadcrumb', 'itemListElement', 'position', 'item', 'name'}:
            fields[subject][key].add((kind, value if kind == 'blank node' else lexical))

    trails = set()
    for owner, kinds in types.items():
        if not any(t.endswith('Page') for t in kinds):
            continue
        if url not in {v for _, v in fields[owner].get('url', {('IRI', owner)})}:
            continue
        for trail_kind, trail in fields[owner]['breadcrumb']:
            require(trail_kind != 'literal' and 'BreadcrumbList' in types.get(trail, ()),
                    f'Unresolved breadcrumb on {url}')
            entries = fields[trail]['itemListElement']
            require(len(entries) >= 2, f'Incomplete breadcrumb on {url}')
            path = {}
            positions_expected = {str(i) for i in range(1, len(entries) + 1)}
            for entry_kind, entry in entries:
                props = fields[entry]
                require(entry_kind != 'literal' and 'ListItem' in types.get(entry, ())
                        and len(props['position']) == 1
                        and any(k == 'literal' and v.strip() for k, v in props['name']),
                        f'Invalid breadcrumb entry on {url}')
                (kind, pos), = props['position']
                require(kind == 'literal' and pos in positions_expected and pos not in path,
                        f'Invalid breadcrumb position on {url}')
                default = {('IRI', url)} if int(pos) == len(entries) else set()
                targets = props.get('item', default)
                require(len(targets) == 1, f'Missing or ambiguous breadcrumb target on {url}')
                (kind, target), = targets
                require(kind != 'blank node' and target.strip(), f'Invalid breadcrumb target on {url}')
                path[pos] = urljoin(url, target)
            require(path[str(len(path))] == url, f'Wrong breadcrumb destination on {url}')
            trails.add(tuple(path[str(i)] for i in range(1, len(path) + 1)))
    return frozenset(trails)


def inspect(doc, url, *, triples=None):
    documents = pages.active_documents(doc)
    pages.check_uri_mappings(documents, terms={'url'})
    if triples is None:
        triples = list(edges.statements(doc, url))
    kind, linked = physician_url(doc, url, triples)
    _, named = pages.collect_nodes(documents, url)
    objects = any(isinstance(v, dict) and '@id' in v
                  for v in relationships.values(named.get(pages.DOCTOR, {}), 'url'))
    return Identity(kind, linked, objects, breadcrumb_trails(url, triples))


def compare(before, after, *, mixed=False):
    """Guard shared pages and identify serialization changes needing a Google retest."""
    retest = []
    for url, new in sorted(after.items()):
        old = before.get(url, Identity(None, False, False, frozenset()))
        if old.ld_kind:
            require(new.ld_kind, f'Lost physician URL on {url}')
        if old.ld_kind == 'IRI':
            require(new.ld_kind == 'IRI', f'Downgraded physician JSON-LD URL on {url}')
        if old.trails:
            require(new.trails and (mixed or old.trails <= new.trails),
                    f'Lost or changed breadcrumb path on {url}')
        if (old.ld_kind, old.md_link, old.object_url) != (new.ld_kind, new.md_link, new.object_url):
            retest.append(dict(page=url, ld=new.ld_kind, microdata=new.md_link,
                               object_url=new.object_url, breadcrumb=bool(new.trails)))
    return retest


def summary(by_url):
    kinds = Counter(x.ld_kind for x in by_url.values() if x.ld_kind)
    return dict(pages=len(by_url), physician_ld=dict(kinds),
                physician_md=sum(x.md_link for x in by_url.values()),
                breadcrumbs=sum(len(x.trails) for x in by_url.values()))


def validate(root):
    public = pages.sitemap(root)
    found = {}
    for path in root.rglob('*.html'):
        url = pages.ORIGIN + pages.route(path.relative_to(root))
        if url in public:
            require(url not in found, f'Duplicate page: {url}')
            found[url] = inspect(pages.load_page(path), url)
    require(found.keys() == public, 'Missing page identity check')
    return summary(found)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dist', type=Path)
    print(json.dumps(validate(parser.parse_args().dist), indent=2))
