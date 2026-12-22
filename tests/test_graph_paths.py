"""Named RDF aliases must reach their descriptions without absorbing unknowns."""
from fnmatch import fnmatchcase
import json
from pathlib import Path
import unittest

from rdflib import BNode, URIRef
from tools.graph_paths import GENID, identifiers, suffixes, updated

ROOT = Path(__file__).resolve().parents[1] / 'dist'


class GraphPaths(unittest.TestCase):
    def test_registries_match_rdf(self):
        for name, expected in updated(ROOT).items():
            self.assertEqual((ROOT / name).read_text(encoding='utf-8'), expected, name)

    def test_route_ownership(self):
        nested, shapes, terms = identifiers(ROOT)
        routes = json.loads((ROOT / '_routes.json').read_bytes())

        def handled(path):
            return (any(fnmatchcase(path, p) for p in routes['include'])
                    and not any(fnmatchcase(path, p) for p in routes['exclude']))

        rules = (line.split() for line in (ROOT / '_redirects').read_text().splitlines()
                 if line.strip() and not line.lstrip().startswith('#'))
        aliases = {p: (t, s) for p, t, s in rules}
        subjects = {'/.well-known/genid/' + k for k in nested} | {'/' + k for k in shapes}
        for path in subjects:
            self.assertTrue(handled(path), path)
            self.assertNotIn(path, aliases)
            self.assertFalse((ROOT / path[1:]).exists())
        for term in terms:
            path = '/ontology/' + term
            self.assertEqual(aliases[path], ('/provenance.jsonld', '303'))
            self.assertFalse(handled(path))
        for path in aliases:
            if path.startswith('/shapes/'):
                self.assertFalse(handled(path), path)

    def test_nested_names_are_exact(self):
        key = 'a' * 32
        terms = [URIRef(GENID + key), BNode(), URIRef('https://example.org/' + key)]
        self.assertEqual(list(suffixes(terms, GENID, r'[a-f0-9]{32}')), [key])
        for suffix in ('', key[:-1], key + '?a', key + '#b', key.upper(), '../' + key):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                list(suffixes([URIRef(GENID + suffix)], GENID, r'[a-f0-9]{32}'))
