"""Check linked-data routes without promoting blank nodes to public pages."""
from fnmatch import fnmatchcase
import json
from pathlib import Path
import unittest
from urllib.parse import unquote, urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[1] / 'dist'
BASE = 'https://www.ghezelbaash.ir/'
DESCRIPTION = '/graph.compact.jsonld'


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
        for path, (target, status) in mapping.items():
            if target not in {DESCRIPTION, '/graph.jsonld'} and not (path in names and status == '303'):
                continue
            with self.subTest(path=path):
                expected = ('/graph.jsonld', '200') if path in videos else (DESCRIPTION, '303')
                self.assertEqual((target, status), expected)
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
