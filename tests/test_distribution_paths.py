"""Resolve local DCAT distribution identifiers without redirecting downloads."""
from fnmatch import fnmatchcase
import json
from pathlib import Path
import unittest
from urllib.parse import urlsplit

from rdflib import Graph, Namespace, RDF

SITE = 'https://www.ghezelbaash.ir'
ROOT = Path(__file__).resolve().parents[1] / 'dist'
DCAT = Namespace('http://www.w3.org/ns/dcat#')


class DistributionPaths(unittest.TestCase):
    def test_distribution_aliases(self):
        rows = [line.split() for line in (ROOT / '_redirects').read_text().splitlines()
                if line.strip() and not line.lstrip().startswith('#')]
        mapping = {path: (target, status) for path, target, status in rows}
        routes = json.loads((ROOT / '_routes.json').read_bytes())

        def routed(path):
            def matches(key):
                return any(fnmatchcase(path, rule) for rule in routes[key])
            return matches('include') and not matches('exclude')

        self.assertTrue(routed('/dcat.ttl'))
        self.assertNotIn('/dcat.ttl', mapping)
        graph = Graph().parse(ROOT / 'dcat.ttl', format='turtle')
        aliases = {urlsplit(str(subject)).path: subject
                   for subject in graph.subjects(RDF.type, DCAT.Distribution)
                   if str(subject).startswith(SITE + '/distribution/')}
        self.assertTrue(aliases)
        self.assertEqual(set(aliases), {p for p in mapping if p.startswith('/distribution/')})
        for path, subject in aliases.items():
            with self.subTest(path=path):
                self.assertEqual(mapping[path], ('/dcat.ttl', '303'))
                self.assertFalse(routed(path))
                self.assertFalse((ROOT / path[1:]).exists())
                downloads = list(graph.objects(subject, DCAT.downloadURL))
                self.assertTrue(downloads)
                for target in downloads:
                    self.assertTrue(str(target).startswith(SITE + '/'))
                    source = urlsplit(str(target)).path
                    self.assertNotIn(source, mapping)
                    self.assertTrue((ROOT / source[1:]).is_file())
