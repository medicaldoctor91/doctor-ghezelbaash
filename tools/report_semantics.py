"""Report page-level structured data differences without assigning value to counts."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from pyld import jsonld

if __package__:
    from . import claim_edges as edges, microdata, pages
else:
    import claim_edges as edges, microdata, pages


def snapshot(doc, url):
    # Scope blank nodes to their source script, then canonicalize the whole
    # page so script order and generated blank node names do not count as edits.
    graph = []
    fields = defaultdict(lambda: defaultdict(set))
    articles = set()
    for index, triples in edges.datasets(doc, url):
        for triple in triples:
            for term in (triple['subject'], triple['object']):
                if term['type'] == 'blank node':
                    term['value'] = f'_:s{index}_{term["value"][2:]}'
            graph.append(triple)
            subject, predicate, value = (triple[k]['value'] for k in ('subject', 'predicate', 'object'))
            if triple['subject']['type'] != 'IRI':
                continue
            if predicate == edges.RDF_TYPE and edges.schema_key(value) in {'Article', 'ScholarlyArticle'}:
                articles.add((subject, edges.schema_key(value)))
            key = edges.schema_key(predicate)
            if key in {'image', 'headline', 'datePublished', 'dateModified'}:
                fields[subject][key].add(value)
    data = jsonld.serialize_nquads({'@default': graph})
    canonical = jsonld.normalize(data, {'algorithm': 'URDNA2015', 'inputFormat': 'application/n-quads',
                                       'format': 'application/n-quads'})
    ld = set(canonical.split('\n')) - {''}
    md = set()
    for scope, subject, props in edges.microdata_scopes(doc, url):
        for kind in scope.get('itemtype', '').split():
            md.add((subject, edges.RDF_TYPE, 'IRI', kind))
        for prop, element in props:
            link = ('itemscope' in element.attrib or element.tag in {
                'a', 'area', 'link', 'audio', 'embed', 'iframe', 'img', 'source', 'track', 'video', 'object'})
            md.add((subject, prop, 'IRI' if link else 'text', microdata.value(element, url)))
    observations = []
    for subject, kind in sorted(articles):
        values = fields[subject]
        observations.append(dict(id=subject, type=kind, local_article=subject == url + '#article',
                                 absent=sorted({'image', 'headline', 'datePublished', 'dateModified'} - values.keys()),
                                 day_only_modified=any(re.fullmatch(r'\d{4}-\d{2}-\d{2}', v)
                                                       for v in values.get('dateModified', ()))))
    return {'ld': ld, 'md': md}, observations


def files(root):
    public = pages.sitemap(root)
    return {url: file for file in root.rglob('*.html')
            if (url := pages.ORIGIN + pages.route(file.relative_to(root))) in public}


def report(previous, current, *, inventory=False, summary=False):
    old, new = files(previous), files(current)
    totals, rows = Counter(), {}
    empty = {'ld': set(), 'md': set()}
    for url in sorted(old.keys() | new.keys()):
        before, _ = snapshot(pages.load_page(old[url]), url) if url in old else (empty, [])
        if url in new:
            after, articles = snapshot(pages.load_page(new[url]), url)
        else:
            after, articles = empty, []
        row = {'articles': articles, 'route': 'added' if url not in old else
               'removed' if url not in new else 'shared'}
        totals[row['route']] += 1
        for article in articles:
            if article['local_article']:
                totals['local_articles'] += 1
                totals['local_day_only_modified'] += int(article['day_only_modified'])
                for key in article['absent']:
                    totals['local_no_direct_' + key] += 1
        for fmt in ('ld', 'md'):
            added, removed = after[fmt] - before[fmt], before[fmt] - after[fmt]
            counts = dict(before=len(before[fmt]), after=len(after[fmt]), added=len(added), removed=len(removed))
            totals.update({fmt + '_' + k: n for k, n in counts.items()})
            row[fmt] = dict(counts=counts, added=sorted(added), removed=sorted(removed))
            if inventory:
                row[fmt]['current'] = sorted(after[fmt])
        if not summary:
            rows[url] = row
    return {'totals': dict(totals), **({} if summary else {'pages': rows})}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('previous', type=Path)
    parser.add_argument('current', type=Path)
    output = parser.add_mutually_exclusive_group()
    output.add_argument('--inventory', action='store_true', help='Also list all current statements.')
    output.add_argument('--summary', action='store_true', help='Show aggregate counts only.')
    print(json.dumps(report(**vars(parser.parse_args())), ensure_ascii=False, indent=2))
