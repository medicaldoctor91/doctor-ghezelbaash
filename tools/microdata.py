"""Cross-check the actual HTML Microdata subset used by the site's Reader pages."""
import argparse
from collections import Counter
from pathlib import Path
from urllib.parse import urljoin
if __package__:
    from . import pages
else:
    import pages

require = pages.require


def is_link(element):
    """Distinguish URL-bearing elements and named scopes from string values."""
    if 'itemscope' in element.attrib:
        return bool(element.get('itemid'))
    if element.tag in ('a', 'area', 'link'):
        return bool(element.get('href'))
    if element.tag in ('audio', 'embed', 'iframe', 'img', 'source', 'track', 'video'):
        return bool(element.get('src'))
    return element.tag == 'object' and bool(element.get('data'))


def value(element, url):
    attrs = element.attrib
    if 'itemscope' in attrs:
        return urljoin(url, attrs['itemid'])
    tag = element.tag
    if tag in {'a', 'area', 'link'}:
        return urljoin(url, attrs['href'])
    if tag in {'audio', 'embed', 'iframe', 'img', 'source', 'track', 'video'}:
        return urljoin(url, attrs['src'])
    if tag == 'object':
        return urljoin(url, attrs['data'])
    if tag == 'meta':
        return attrs['content']
    if tag in {'data', 'meter'}:
        return attrs['value']
    if tag == 'time' and 'datetime' in attrs:
        return attrs['datetime']
    return element.text_content()


def properties(scope, ids):
    stack = list(scope)
    for key in scope.get('itemref', '').split():
        require(key in ids, f'Unresolved itemref {key}')
        stack.append(ids[key])
    seen = {scope}
    while stack:
        element = stack.pop()
        if element.tag in {'template', 'noscript'}:
            continue
        require(element not in seen, 'Duplicate or cyclic itemref')
        seen.add(element)
        for prop in element.get('itemprop', '').split():
            yield prop, element
        if 'itemscope' not in element.attrib:
            stack.extend(element)


def check(doc, url, named, *, scientific=None):
    ids = {e.get('id'): e for e in doc.xpath('//*[@id]')}
    scopes = doc.xpath('//*[@itemscope]')
    if not scopes and url == pages.ORIGIN + '/' and scientific is not None:
        # Google accepted the complete home document only after its redundant
        # Microdata was removed. The scientific-backed JSON-LD remains active.
        # This is a homepage-only alternative, not permission for empty markup.
        require(not doc.xpath('//*[@itemprop or @itemref or @itemtype or @itemid]'),
                'Orphan homepage Microdata property')
        if __package__:
            from .semantic import check_profile
        else:
            from semantic import check_profile
        from lxml import etree
        # XML serialization would escape '&' inside JSON-LD raw-text scripts.
        check_profile(scientific, etree.tostring(doc, encoding='unicode', method='html'))
        pages.check_schema(doc, url, {url})
        return 0, 0
    require(scopes, 'Missing page Microdata')
    require(not doc.xpath('//*[@itemref or @itemtype or @itemid][not(@itemscope)]'),
            'Scope metadata outside itemscope')
    used, subjects, count = set(), set(), 0
    for scope in scopes:
        require(bool(scope.get('itemid')), 'Missing canonical itemid')
        key = urljoin(url, scope.get('itemid'))
        require(key in named, f'Unknown Microdata entity {key}')
        ref = named[key]
        tokens = scope.get('itemtype', '').split()
        require(all(t.startswith('https://schema.org/') for t in tokens),
                f'Expected an absolute Schema.org itemtype for {key}')
        kinds = {t.removeprefix('https://schema.org/') for t in tokens}
        require(kinds and kinds <= pages.types(ref), f'Conflicting itemtype for {key}')
        root = any(t.endswith('Page') for t in kinds) and not scope.get('itemprop')
        if root:
            subjects.add(key)
            require(url in {pages.address(v, url) for v in pages.as_list(ref.get('url', []))},
                    'Page scope conflicts with canonical URL')
        seen, physician_roles = set(), set()
        for prop, element in properties(scope, ids):
            used.add(element)
            target = value(element, url)
            expected = set()
            # Accept the absolute spelling of a Schema.org predicate when
            # the compact key is absent. Never mask a stale compact claim.
            for item in pages.as_list(ref.get(prop, ref.get('https://schema.org/' + prop, []))):
                if isinstance(item, dict):
                    item = item.get('@id', item.get('@value'))
                if item is not None:
                    expected.add(str(item))
            # Only presentation whitespace on a display name is insignificant.
            # URLs, identifiers, answer text and other fields remain exact.
            if prop == 'name' and 'itemscope' not in element.attrib:
                target = target.strip()
                expected = {name.strip() for name in expected}
            require(target in expected, f'Microdata differs from JSON-LD at {key} {prop}: {target[:95]}')
            if target == pages.DOCTOR and 'itemscope' in element.attrib:
                physician_roles.add(prop)
            seen.add(prop)
            count += 1
        if root and ref.get('mainEntity'):
            require('mainEntity' in seen, f'No primary subject for {key}')
        if root:
            for role in ('author', 'publisher'):
                entities = pages.as_list(ref.get(role, []))
                if any(isinstance(v, dict) and v.get('@id') == pages.DOCTOR for v in entities):
                    require(role in physician_roles, f'Missing physician {role} on {key}')
        if 'Article' in kinds:
            require({'headline', 'author'} <= seen, 'Article lost its headline or author')
        if 'Question' in kinds:
            require({'name', 'acceptedAnswer'} <= seen, 'Incomplete editorial question')
        if 'Answer' in kinds:
            require('text' in seen, 'Answer lost its text')
    require(len(subjects) == 1, 'Expected one canonical page scope')
    require(used == set(doc.xpath('//*[@itemprop]')), 'Orphan Microdata property')
    return len(scopes), count


def validate(root):
    total = Counter()
    published = pages.sitemap(root)
    scientific = None
    for file in sorted(root.rglob('*.html')):
        url = pages.ORIGIN + pages.route(file.relative_to(root))
        if url not in published:
            continue
        doc = pages.load_page(file)
        _, named = pages.collect_nodes(pages.active_documents(doc), url)
        try:
            if url == pages.ORIGIN + '/' and not doc.xpath('//*[@itemscope]'):
                if __package__:
                    from .semantic import turtle
                else:
                    from semantic import turtle
                scientific = turtle(root, 'graph.ttl')
            scopes, props = check(doc, url, named, scientific=scientific)
        except (ValueError, KeyError) as err:
            raise ValueError(f'{url}: {err}') from err
        total.update(pages=1, scopes=scopes, properties=props)
        if not scopes:
            total.update(jsonld_profiles=1)
    require(total['pages'] == len(published), 'Missing Microdata page for sitemap entry')
    return dict(total)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('dist', type=Path)
    print(validate(cli.parse_args().dist))
