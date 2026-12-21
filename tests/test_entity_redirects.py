"""Check linked-data routes without promoting blank nodes to public pages."""
from fnmatch import fnmatchcase
import json
from pathlib import Path
import unittest
from urllib.parse import unquote, urljoin, urlsplit

from tools.check_dist_dependencies import graph_alias_headers, parse_headers

ROOT = Path(__file__).resolve().parents[1] / 'dist'
BASE = 'https://www.ghezelbaash.ir/'
DESCRIPTION = '/graph.compact.jsonld'
# The canonicalHostAliases rules at 592c5947419b0a450e648560f015bd8c7e605826
# served the full graph at these former document URLs. They were never
# alternate IRIs for any one physician, procedure or other graph subject.
GRAPH_DOCUMENTS = {
    '/aesthetic_medicine_knowledge_kermanshah_fa.json',
    '/ai-discovery-index.json',
    '/authority-signals.json',
    '/brand-kb.ghezelbaash.ai-public.json',
    '/dataset.json',
    '/entity-hardening-index.json',
    '/kb/graph-ghezelbaash-final.jsonld',
    '/kg/',
    '/kg/entity.jsonld',
    '/kg/graph.jsonld',
    '/page-context.json',
    '/regulatory.json',
    '/research.json',
    '/research/',
    '/routes.json',
    '/seo-aeo-index.json',
    '/service-taxonomy.json',
    '/services.json',
}



def named_paths(graph):
    """Only site-owned HTTP subjects. A fragment belongs to its containing URL."""
    base = graph['@context'].get('@base', BASE)
    for node in graph['@graph']:
        subject = node.get('@id')
        if not subject or subject.startswith('_:'):
            continue
        url = urljoin(base, subject)
        parts = urlsplit(url)
        if (url.startswith(BASE) and not parts.fragment and not parts.query
                and not parts.path.startswith('/.well-known/genid/')):
            yield unquote(parts.path)


class EntityRedirects(unittest.TestCase):
    def check_subject_alias(self, path, route, videos):
        # Classify by the subject before examining the candidate destination.
        # The home heading and the provenance aliases have distinct policies.
        if path in videos:
            expected = ('/graph.jsonld', '200')
        elif path.startswith('/provenance.jsonld/'):
            expected = ('/provenance.jsonld', '200')
        elif path == '/saeed-ghezelbash-aesthetic-medicine':
            expected = ('/#' + path[1:], '301')
        else:
            expected = (DESCRIPTION, '303')
        self.assertEqual(route, expected)

    def test_service_alias_cannot_silently_become_an_html_route(self):
        path = '/procedure-botulinum-toxin-aesthetic-treatment'
        self.check_subject_alias(path, (DESCRIPTION, '303'), set())
        for status in ('200', '301', '302', '303'):
            with self.subTest(status=status), self.assertRaises(AssertionError):
                self.check_subject_alias(path, ('/filler', status), set())

    def check_documents(self, mapping, names, files, headers, removals):
        target = '/graph.jsonld'
        self.assertFalse(GRAPH_DOCUMENTS & (names | files))
        self.assertIn('<' + BASE + 'graph.jsonld>; rel=canonical', headers[target]['link'])
        self.assertEqual(headers[target]['access-control-allow-origin'], '*')
        self.assertEqual(headers[target]['content-type'].split(';')[0], 'application/ld+json')
        # Check the complete set in both directions, including missing aliases.
        self.assertEqual({p for p, (dest, _) in mapping.items()
                          if dest == target and p not in names}, GRAPH_DOCUMENTS)
        for path in GRAPH_DOCUMENTS:
            self.assertEqual(mapping[path], (target, '200'), path)
            self.assertEqual(headers.get(path), headers[target], path)
            self.assertEqual(removals.get(path), removals[target], path)

    def test_document_alias_cannot_replace_a_subject_or_lose_its_headers(self):
        routes = {p: ('/graph.jsonld', '200') for p in GRAPH_DOCUMENTS}
        headers, removals = parse_headers((ROOT / '_headers').read_text())

        def check(mapping=routes, subjects=frozenset(), files=frozenset(), blocks=headers):
            self.check_documents(mapping, subjects, files, blocks, removals)

        check()
        path = '/services.json'
        for dest in (('/filler', '200'), (DESCRIPTION, '303'), ('/graph.jsonld', '301')):
            with self.subTest(dest=dest), self.assertRaises(AssertionError):
                check({**routes, path: dest})
        with self.assertRaises(AssertionError):
            check({p: dest for p, dest in routes.items() if p != path})
        with self.assertRaises(AssertionError):
            check({**routes, '/new.json': routes[path]})
        with self.assertRaises(AssertionError):
            check(subjects={path})
        with self.assertRaises(AssertionError):
            check(files={path})
        for key in ('link', 'access-control-allow-origin', 'content-type'):
            with self.subTest(key=key), self.assertRaises(AssertionError):
                check(blocks={**headers, path: {k: v for k, v in headers[path].items() if k != key}})

    def test_subject_and_document_headers_cannot_be_swapped(self):
        subject, document = '/video-kurdish-patient-experience', '/services.json'
        headers, removals = parse_headers((ROOT / '_headers').read_text())

        def valid(path, block):
            return graph_alias_headers(path, BASE.rstrip('/'), {BASE + subject[1:]},
                                       {**headers, path: block}, removals)

        for path, other in ((subject, document), (document, subject)):
            with self.subTest(path=path):
                self.assertTrue(valid(path, headers[path]))
                self.assertFalse(valid(path, headers[other]))
                self.assertFalse(valid(path, {}))
                self.assertFalse(valid(path, {**headers[path], 'link': ''}))

    def test_graph_subject_routes(self):
        full = json.loads((ROOT / 'graph.jsonld').read_bytes())
        names = set(named_paths(full))
        # Video IRIs have direct, per-video headers, media and watch pages.
        # All other graph aliases point at one cacheable document containing
        # the same RDF. Their identity is the subject IRI, not the document.
        videos = {unquote(urlsplit(urljoin(BASE, node['@id'])).path)
                  for node in full['@graph']
                  if 'VideoObject' in (node.get('@type') if isinstance(node.get('@type'), list)
                                       else [node.get('@type')])
                  and node.get('@id', '').startswith(BASE) and '#' not in node['@id']}
        compact = set(named_paths(json.loads((ROOT / DESCRIPTION[1:]).read_bytes())))
        self.assertEqual(names, compact)
        files = {'/' + p.relative_to(ROOT).as_posix() for p in ROOT.rglob('*') if p.is_file()}
        pages = {'/' if path == '/index.html' else path[:-5]
                 for path in files if path.endswith('.html')}
        rows = [line.split() for line in (ROOT / '_redirects').read_text().splitlines()
                if line.strip() and not line.lstrip().startswith('#')]
        static = [row for row in rows if '*' not in row[0] and ':' not in row[0]]
        self.assertLessEqual(len(static), 2000)
        self.assertLessEqual(len(rows) - len(static), 100)
        mapping = {unquote(path): (target, status) for path, target, status in static}
        self.assertEqual(len(mapping), len(static))
        self.assertEqual(names - files - pages - mapping.keys(), set())
        routes = json.loads((ROOT / '_routes.json').read_bytes())
        self.assertLessEqual(len(routes['include']) + len(routes['exclude']), 100)
        self.assertNotIn(DESCRIPTION, mapping)
        headers, removals = parse_headers((ROOT / '_headers').read_text())
        self.check_documents(mapping, names, files | pages, headers, removals)
        for path, (target, status) in mapping.items():
            if path not in names and target not in {DESCRIPTION, '/graph.jsonld'}:
                continue
            with self.subTest(path=path):
                if path not in GRAPH_DOCUMENTS:
                    self.check_subject_alias(path, (target, status), videos)
                    self.assertIn(path, names)
                self.assertNotIn(path, files | pages)
                routed = (any(fnmatchcase(path, rule) for rule in routes['include'])
                          and not any(fnmatchcase(path, rule) for rule in routes['exclude']))
                self.assertFalse(routed, 'Worker shadows an exact Pages redirect')

    def test_canonical_references_survive_native_aliases(self):
        # A direct rewrite may be fetched under any local alias or preview
        # hostname. Never let a relative @id denote the retrieval host.
        document = json.loads((ROOT / 'graph.jsonld').read_bytes())
        subjects = {node['@id'] for node in document['@graph'] if '@id' in node}
        office = BASE + 'dr-saeed-ghezelbash-aesthetic-clinic-kermanshah'
        physician = BASE + '#saeed-ghezelbash'
        self.assertTrue({physician, office} <= subjects)
        self.assertTrue(all(urlsplit(t).scheme or t.startswith('_:') for t in subjects))
        def walk(node):
            if isinstance(node, dict):
                if node.get('@id', '').startswith('/'):
                    self.assertEqual(document['@context'].get('@base'), BASE)
                    resolved = urljoin(BASE, node['@id'])
                    self.assertTrue(resolved.startswith(BASE))
                    self.assertIn(resolved, subjects)
                    self.assertNotIn(resolved, (physician, office))
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk(document['@graph'])

    def test_identifier_boundaries(self):
        graph = {'@context': {'@base': BASE}, '@graph': [{'@id': x} for x in (
            'identifier-person-irimc', '#saeed-ghezelbash', 'botox#article',
            'foo?subject=1', '.well-known/genid/token', '_:anon', 'https://example.org/a'
        )]}
        self.assertEqual(set(named_paths(graph)), {'/identifier-person-irimc'})
