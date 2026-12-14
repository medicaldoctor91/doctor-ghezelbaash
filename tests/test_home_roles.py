"""Home roles are determined from projected relationships, not just output types."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from rdflib import Graph, RDF, URIRef
from tools import pages, semantic as sem


DIST = Path(__file__).resolve().parents[1] / 'dist'


class HomeRoles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = sem.turtle(DIST, 'graph.ttl')
        document, = pages.active_documents(pages.load_page(DIST / 'index.html'))
        cls.context = document['@context']
        cls.nodes = pages.collect_nodes([document], str(sem.SITE))[1]

    def verify(self, nodes, source=None):
        data = {'@context': self.context, '@graph': list(nodes.values())}
        html = '<head><script type="application/ld+json">' + json.dumps(data) + '</script></head>'
        return sem.check_profile(self.source if source is None else source, html)[0]

    def targets(self, kind):
        selected = [k for k, v in self.nodes.items() if kind in pages.types(v)
                    and (URIRef(k), RDF.type, sem.SC[kind]) in self.source]
        self.assertTrue(selected, kind)
        return selected

    def test_reordered_projection_and_unexpanded_mention(self):
        # A documented mention alone must not imply provision by the physician.
        nodes = dict(reversed(deepcopy(self.nodes).items()))
        baseline = self.verify(nodes)
        page, = (p for p in baseline.subjects(RDF.type, sem.SC.ProfilePage)
                 if (p, sem.SC.url, URIRef(str(sem.SITE))) in baseline)
        other = URIRef('urn:test:mentioned-service')
        source = Graph() + self.source
        source.add((other, RDF.type, sem.SC.Service))
        source.add((page, sem.SC.mentions, other))
        node = nodes[str(page)]
        node['mentions'] = pages.as_list(node.get('mentions', [])) + [{'@id': str(other)}]
        expanded = self.verify(nodes, source)
        self.assertIn((page, sem.SC.mentions, other), expanded)
        self.assertNotIn((other, sem.SC.provider, sem.DOC), expanded)

    def test_losing_type_cannot_hide_a_missing_role(self):
        for kind, role in [('ImageObject', 'creator'), ('Service', 'provider')]:
            for key in self.targets(kind):
                with self.subTest(entity=key):
                    nodes = deepcopy(self.nodes)
                    del nodes[key]['@type'], nodes[key][role]
                    with self.assertRaisesRegex(ValueError, 'Missing projected type'):
                        self.verify(nodes)

    def test_each_documented_image_credit_is_required(self):
        for key in self.targets('ImageObject'):
            for field in ('creditText', 'copyrightNotice', 'license', 'acquireLicensePage'):
                if (URIRef(key), sem.SC[field], None) not in self.source:
                    continue
                with self.subTest(image=key, field=field):
                    nodes = deepcopy(self.nodes)
                    del nodes[key][field]
                    with self.assertRaisesRegex(ValueError, 'Missing image credit'):
                        self.verify(nodes)


if __name__ == '__main__':
    unittest.main()
