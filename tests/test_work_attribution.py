"""PROV is distinct from authorship, publication, service delivery and review."""
from collections import Counter
import json
import re
from pathlib import Path
import unittest

from pyld import jsonld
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


def credit_subjects(value):
    """Count separate declarations before conversion to an RDF set."""
    if isinstance(value, list):
        for item in value:
            yield from credit_subjects(item)
    elif isinstance(value, dict):
        for _ in value.get(PREDICATE, []):
            yield value.get('@id')
        for child in value.values():
            yield from credit_subjects(child)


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
        expanded = [jsonld.expand(obj, {'base': url, 'documentLoader': claim_edges.offline_loader})
                    for obj in pages.active_documents(doc)]
        self.assertEqual(Counter(credit_subjects(expanded)), Counter(typed & self.works), url)
        roles = set()
        for s, p, k, v, _ in triples:
            if s in typed & self.works and claim_edges.schema_key(p) in ('author', 'creator'):
                self.assertEqual((k, v), ('IRI', DOCTOR))
                roles.add((s, claim_edges.schema_key(p)))
        # Require the local byline where it is projected. Some distribution
        # records and summaries only carry the creator in the full edition.
        for s, p, kind, value, _ in triples:
            if s not in self.works or p != claim_edges.RDF_TYPE or kind != 'IRI':
                continue
            t = claim_edges.schema_key(value)
            if t in ('Article', 'Answer') or (t and t.endswith('Page')):
                self.assertIn((s, 'author'), roles, url)
            if t in ('VideoObject', 'ImageObject'):
                self.assertIn((s, 'creator'), roles, url)
        return actual

    def test_only_defined_works_in_this_html(self):
        for file in DIST.rglob('*.html'):
            url = pages.ORIGIN + pages.route(file.relative_to(DIST))
            with self.subTest(url=url):
                self.check_projection(pages.load_page(file), url)

    def test_rdflib_matches_expanded_attribution(self):
        # A second processor reads the compact documents, not PyLD's output.
        # Substitute the same pinned context and reject all other remote imports.
        for file in DIST.rglob('*.html'):
            url = pages.ORIGIN + pages.route(file.relative_to(DIST))
            doc = pages.load_page(file)
            wanted = Counter((s, URIRef(v)) for s, p, k, v, _ in claim_edges.statements(doc, url)
                             if p == PREDICATE and k == 'IRI')
            seen = Counter()
            for data in pages.active_documents(doc):
                if '@context' in data:
                    data['@context'] = [
                        claim_edges.offline_loader(c, {})['document']['@context']
                        if isinstance(c, str) else c
                        for c in pages.as_list(data['@context'])]
                graph = semantic.local_jsonld(json.dumps(data), url)
                seen.update((str(s), o) for s, o in graph.subject_objects(PROV.wasAttributedTo))
            self.assertEqual(seen, wanted, url)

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
        article, = [x for x in data['@graph'] if x.get('@id') == work and 'author' in x]

        def credit_term(item):
            # Locate the predicate by expansion so the fixture edits the real
            # attribution even when the compact term is renamed.
            terms = []
            for key, value in item.items():
                if key.startswith('@'):
                    continue
                probe = {'@context': data['@context'], '@id': work, key: value}
                expanded = jsonld.expand(probe, {'base': url, 'documentLoader': claim_edges.offline_loader})
                if any(PREDICATE in subject for subject in expanded):
                    terms.append(key)
            self.assertEqual(len(terms), 1)
            return terms[0]

        term = credit_term(article)
        alias = 'alternateCredit' if term != 'alternateCredit' else 'anotherCredit'
        renamed = json.loads(original, object_hook=lambda obj: {
            alias if key == term else key: value for key, value in obj.items()})
        script.text = json.dumps(renamed)
        self.assertEqual(self.check_projection(doc, url), rows)
        renamed_article, = [x for x in renamed['@graph'] if x.get('@id') == work and alias in x]
        renamed_article[alias] = {'@value': DOCTOR}
        script.text = json.dumps(renamed)
        with self.assertRaises(AssertionError):
            self.check_projection(doc, url)

        wrong = next(x['@id'] for x in data['@graph'] if 'PhysiciansOffice' in pages.types(x))
        # The RDF set can conceal a second copy in the very same document.
        for change in ('repeat node', 'erase author'):
            modified = json.loads(original)
            item = next(x for x in modified['@graph'] if x.get('@id') == work)
            if change == 'repeat node':
                modified['@graph'].append(item.copy())
            else:
                del item['author']
            script.text = json.dumps(modified)
            with self.subTest(change=change), self.assertRaises(AssertionError):
                self.check_projection(doc, url)
        for value in ({'@value': DOCTOR}, {'@id': wrong}, None):
            with self.subTest(value=value):
                article[term] = value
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
