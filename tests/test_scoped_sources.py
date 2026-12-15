"""Verify actual Web Annotation triples against both public evidence records."""
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unittest
from urllib.parse import urldefrag

from tools import claim_edges, evidence, pages
from tools.evidence import OA, ONT, SC, SITE

DIST = Path(__file__).resolve().parents[1] / 'dist'
SUPPORT = ('evidenceKind', 'scope', 'supportRelation', 'supportNote', 'sourceSection',
           'verificationBasis', 'checkedAt')


def read(file):
    return json.loads((DIST / file).read_bytes())


def literal(text):
    return json.dumps([text, None, 'http://www.w3.org/2001/XMLSchema#string'],
                      ensure_ascii=False, separators=(',', ':'))


class ScopedSources(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        mapping = read('fact-map.json')
        cls.review = mapping['physicianReview']
        cls.facts = evidence.index(mapping['records'], 'answerId')
        cls.pending = {x['answerId'] for x in read('editorial-answer-map.json')['records']}
        cls.graph = evidence.index(read('graph.jsonld')['@graph'], '@id')
        cls.prov = evidence.index(read('provenance.jsonld')['@graph'], '@id')
        cls.annotations = defaultdict(list)
        for node in cls.prov.values():
            target = node.get(OA + 'hasTarget', {})
            if OA + 'hasSelector' in target:
                answer = target[OA + 'hasSource']['@id']
                cls.annotations[urldefrag(answer).url].append(node)

    def expected(self, url, doc):
        rows = []
        sources = set()
        for item in self.annotations.get(url, []):
            target = item[OA + 'hasTarget']
            selector = target[OA + 'hasSelector']
            source = item[OA + 'hasBody']['@id']
            aid = target[OA + 'hasSource']['@id']
            quote = selector[OA + 'exact']
            fact = self.facts[aid]
            anchor, = doc.xpath('//*[@id=$fragment]', fragment=urldefrag(aid).fragment)
            text = anchor.text_content()
            self.assertEqual(text, fact['answer'])
            self.assertEqual(sha256(text.encode()).hexdigest(), item[ONT + 'answerHashSha256'])
            self.assertEqual(text.count(quote), 1)
            binding, = [b for b in fact['evidenceBindings']
                        if b['sourceId'] == source and b['supportedText'] == quote]
            for field in SUPPORT:
                self.assertEqual(item[ONT + field], binding[field])
            self.assertEqual(item[ONT + 'scope'], 'specific-assertion-only')
            if binding['evidenceKind'] == 'clinical-content':
                self.assertIn(source, doc.xpath('//aside[@data-sources-for=$id]//a/@href',
                                                id=urldefrag(aid).fragment))
            else:
                self.assertEqual(item[ONT + 'supportedEntity']['@id'], binding['supportedEntityId'])
            sources.add(source)
            for entity in (item, target, selector):
                key = entity['@id']
                rows.append((key, claim_edges.RDF_TYPE, 'IRI', entity['@type']))
                for prop, value in entity.items():
                    if prop.startswith(OA) or prop in {ONT + f for f in (*SUPPORT, 'supportedEntity')}:
                        rows.append((key, prop, 'IRI', value['@id']) if isinstance(value, dict)
                                    else (key, prop, 'literal', literal(value)))
        for key in sources:
            if key != self.graph[key]['url']:
                rows.append((key, SC + 'url', 'IRI', self.graph[key]['url']))
        return Counter(rows)

    def check_page(self, doc, url):
        expected = self.expected(url, doc)
        subjects = {s for s, _, _, _ in expected}
        got = Counter()
        for s, p, k, v, _ in claim_edges.statements(doc, url):
            if s in subjects or p.startswith(OA) or v == OA + 'Annotation':
                got[s, p, k, v] += 1
            if s in self.facts or s in self.pending:
                self.assertNotEqual(claim_edges.schema_key(p), 'citation')
        self.assertEqual(got, expected, url)

    def test_exact_scopes_and_unbound_controls(self):
        evidence.check_review(self.review, self.facts, self.prov)
        visited = set()
        for file in DIST.rglob('*.html'):
            url = pages.ORIGIN + pages.route(file.relative_to(DIST))
            with self.subTest(url=url):
                self.check_page(pages.load_page(file), url)
                visited.add(url)
        self.assertTrue(self.annotations.keys() <= visited)

    def test_review_digest_cannot_change(self):
        key = next(x['@id'] for rows in self.annotations.values() for x in rows)
        bad = {**self.prov[key], ONT + 'approvedConfigSha256': '0' * 64}
        with self.assertRaisesRegex(ValueError, 'review annotation'):
            evidence.check_review(self.review, self.facts, {**self.prov, key: bad})

    def test_reject_swaps_wider_quotes_and_dropped_limits(self):
        tested = set()
        for url, annotations in self.annotations.items():
            for item in annotations:
                relation = item[ONT + 'supportRelation']
                if relation in tested:
                    continue
                doc = pages.load_page(DIST / (url.removeprefix(SITE) + '.html'))
                target = item[OA + 'hasTarget']
                aid = target[OA + 'hasSource']['@id']
                quote = target[OA + 'hasSelector'][OA + 'exact']
                full = self.facts[aid]['answer']
                self.check_page(doc, url)
                script, = [s for s in doc.xpath('//script[@type="application/ld+json"]')
                           if quote in s.text and relation in s.text]
                original = script.text
                for value, wrong in ((item[OA + 'hasBody']['@id'], SITE + 'wrong-source'),
                                     (relation, 'unqualified'), (quote, full if full != quote else quote + '…'),
                                     (item[ONT + 'scope'], 'whole-answer')):
                    with self.subTest(scope=relation, change=wrong):
                        script.text = original.replace(json.dumps(value, ensure_ascii=False),
                                                       json.dumps(wrong, ensure_ascii=False), 1)
                        with self.assertRaises(AssertionError):
                            self.check_page(doc, url)
                script.text = original
                changed = deepcopy(doc)
                changed.get_element_by_id(urldefrag(aid).fragment).text = 'Changed answer'
                with self.assertRaises(AssertionError):
                    self.check_page(changed, url)
                tested.add(relation)
        self.assertTrue(tested)
