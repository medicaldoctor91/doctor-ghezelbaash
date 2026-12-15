"""Independent Open Graph checks shared by raw HTML and live Reader snapshots."""
from collections import Counter

from tools.pages import require, types
from tools.relationships import DOCTOR, HOME, refs

ARTICLE_NS = 'https://ogp.me/ns/article#'


def article_dates(edition):
    """The full edition identifies the eligible pages, even if a projection is missing."""
    dates = {}
    for key, node in edition.items():
        if 'Article' not in types(node) or not key.endswith('#article'):
            continue
        url = key.removesuffix('#article')
        require(refs(node, 'url') == {url} and refs(node, 'author') == {DOCTOR},
                f'{url}: inconsistent edition article')
        modified, = refs(node, 'dateModified')
        dates[url] = modified
    return dates


def article_namespace(meta):
    """Resolve the nearest RDFa declaration. This does not model a particular crawler."""
    for node in (meta, *meta.iterancestors()):
        tokens = node.get('prefix', '').split()
        require(len(tokens) % 2 == 0 and all(t.endswith(':') for t in tokens[::2]),
                f'Malformed prefix declaration on {node.tag}')
        bindings = [iri for key, iri in zip(tokens[::2], tokens[1::2])
                    if key.lower() == 'article:']
        require(len(bindings) <= 1, f'Ambiguous article prefix on {node.tag}')
        if bindings:
            return bindings[0]
        if node.get('xmlns:article') is not None:
            return node.get('xmlns:article')


def check_article_meta(doc, url, dates):
    """Require one value per independent property, without sorting other OG arrays."""
    expected = []
    if url in dates:
        expected = [('article:author', HOME), ('article:modified_time', dates[url])]
        require(doc.xpath('//head/meta[@property="og:type"]/@content') == ['article'],
                f'{url}: expected og:type article')
    actual = []
    for meta in doc.xpath('//meta[@property]'):
        for prop in meta.get('property').split():
            if not prop.lower().startswith('article:'):
                continue
            require(meta.getparent().tag == 'head' and meta.get('property') == prop,
                    f'{url}: invalid placement or grouping of {prop}')
            require(article_namespace(meta) == ARTICLE_NS,
                    f'{url}: wrong effective namespace for {prop}')
            actual.append((prop, meta.get('content')))
    require(Counter(actual) == Counter(expected),
            f'{url}: article metadata {actual} differs from edition {expected}')
