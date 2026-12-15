"""PROV is distinct from authorship, publication, service delivery and review."""
from collections import Counter
import json
import re
from pathlib import Path
import unittest

from rdflib import URIRef
from rdflib.namespace import PROV

from tools import claim_edges, pages, semantic
from tools.relationships import DOCTOR, HOME

DIST = Path(__file__).resolve().parents[1] / 'dist'
PREDICATE = str(PROV.wasAttributedTo)


def eligible(edition):
    """Require the exact edition triple and sole documented authorship or creation."""
    doctor = URIRef(DOCTOR)
    result = set()
    for work in edition.subjects(PROV.wasAttributedTo, doctor):
        credits = set(edition.objects(work, semantic.SC.author | semantic.SC.creator))
        # A partial byline can still have a positional credit (e.g. fifth-listed
        # author). Do not publish a single PROV actor for a joint work.
        partial = any(re.search(r'listed author|author \d+ of \d+', str(v), re.I)
                      for v in edition.objects(work, semantic.SC.creditText))
        if credits == {doctor} and not partial:
            result.add(str(work))
    return result


class WorkAttribution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.works = eligible(semantic.turtle(DIST, 'graph.ttl'))

    def check_projection(self, doc, url):
        triples = list(claim_edges.statements(doc, url))
        typed = {s for s, p, k, v, _ in triples if p == claim_edges.RDF_TYPE and k == 'IRI'}
        expected = Counter((s, 'IRI', DOCTOR) for s in typed & self.works)
        actual = Counter((s, k, v) for s, p, k, v, _ in triples if p == PREDICATE)
        self.assertEqual(actual, expected, url)
        for s, p, k, v, _ in triples:
            if s in typed & self.works and claim_edges.schema_key(p) in ('author', 'creator'):
                self.assertEqual((k, v), ('IRI', DOCTOR))
        return actual

    def test_only_defined_works_in_this_html(self):
        for file in DIST.rglob('*.html'):
            url = pages.ORIGIN + pages.route(file.relative_to(DIST))
            with self.subTest(url=url):
                self.check_projection(pages.load_page(file), url)

    def test_joint_work_with_only_one_named_author(self):
        graph = semantic.Graph()
        work = URIRef(HOME + 'talk')
        graph.add((work, PROV.wasAttributedTo, URIRef(DOCTOR)))
        graph.add((work, semantic.SC.author, URIRef(DOCTOR)))
        self.assertIn(str(work), eligible(graph))
        graph.add((work, semantic.SC.creditText, semantic.Literal('Fifth-listed author')))
        self.assertNotIn(str(work), eligible(graph))

    def test_invalid_or_duplicate_credit(self):
        url = HOME + 'botox'
        doc = pages.load_page(DIST / 'botox.html')
        rows = self.check_projection(doc, url)
        work = url + '#article'
        self.assertIn((work, 'IRI', DOCTOR), rows)
        script = next(e for e in doc.xpath('//script[@type="application/ld+json"]')
                      if work in e.text and PREDICATE in e.text)
        original = script.text
        data = json.loads(original)
        article, = [x for x in data['@graph'] if x.get('@id') == work and 'at' in x]
        wrong = next(x['@id'] for x in data['@graph'] if 'PhysiciansOffice' in pages.types(x))
        for value in ({'@value': DOCTOR}, {'@id': wrong}, None):
            with self.subTest(value=value):
                article['at'] = value
                script.text = json.dumps(data)
                with self.assertRaises(AssertionError):
                    self.check_projection(doc, url)
        script.text = original.replace(PREDICATE, 'https://schema.org/at')
        with self.assertRaises(AssertionError):
            self.check_projection(doc, url)
        script.text = original
        for subject in (work, wrong, HOME + 'unrelated'):
            extra = doc.makeelement('script', type='application/ld+json')
            extra.text = json.dumps({'@id': subject, PREDICATE: {'@id': DOCTOR}})
            script.addnext(extra)
            with self.subTest(subject=subject), self.assertRaises(AssertionError):
                self.check_projection(doc, url)
            extra.drop_tree()
