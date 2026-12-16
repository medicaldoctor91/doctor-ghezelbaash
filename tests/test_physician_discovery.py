"""Check the short representations against the published scientific edition."""
import json
from pathlib import Path
import re
import unittest
from urllib.parse import urljoin
from xml.etree import ElementTree

from rdflib import Literal, RDF, URIRef
from rdflib.namespace import PROV

from tools import claim_edges, pages, semantic
from tools.semantic import DOC, SC


DIST = Path(__file__).resolve().parents[1] / 'dist'
ALIASES = {'سعيد قزلباش', 'سەعید قزلباش'}


def displayed_credits(item, inherited=frozenset({str(PROV.wasAttributedTo)})):
    """An RDF-equivalent alias in a value can still display as just 'dr' in a consumer."""
    if isinstance(item, list):
        for child in item:
            yield from displayed_credits(child, inherited)
    elif isinstance(item, dict):
        terms = set(inherited)
        for context in pages.as_list(item.get('@context')):
            if isinstance(context, dict):
                for key, term in context.items():
                    terms.discard(key)
                    if (term.get('@id') if isinstance(term, dict) else term) == str(PROV.wasAttributedTo):
                        terms.add(key)
        for key, child in item.items():
            if key in terms:
                for target in pages.as_list(child):
                    yield target.get('@id') if isinstance(target, dict) else target
            if key != '@context':
                yield from displayed_credits(child, terms)


class PhysicianDiscovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.edition = semantic.turtle(DIST, 'graph.ttl')

    def test_compact_predicate_is_fine_but_a_value_alias_is_visible(self):
        example = {'@context': {'by': {'@id': str(PROV.wasAttributedTo), '@type': '@vocab'},
                                'dr': str(DOC)}, 'by': 'dr'}
        self.assertNotEqual(list(displayed_credits(example)), [str(DOC)])
        for target in (str(DOC), {'@id': str(DOC)}):
            example['by'] = target
            self.assertEqual(list(displayed_credits(example)), [str(DOC)])

    def test_markdown_skip_link_reaches_the_html_main(self):
        markdown = (DIST / 'index.md').read_text(encoding='utf-8')
        href, = re.findall(r'^\[پرش به محتوای اصلی\]\(([^)]+)\)', markdown, re.M)
        target, = pages.load_page(DIST / 'index.html').xpath('//main[@id]')
        self.assertEqual(urljoin(pages.ORIGIN + '/index.md', href),
                         pages.ORIGIN + '/#' + target.get('id'))

    def test_roles_in_the_short_indexes_have_the_same_direction_as_the_graph(self):
        knowledge = ElementTree.parse(DIST / 'knowledge.xml')
        person, office = knowledge.find('physician'), knowledge.find('clinic')
        self.assertEqual(person.get('id'), str(DOC))
        self.assertNotEqual(person.get('id'), office.get('id'))
        self.assertIn((URIRef(office.attrib['id']), RDF.type, SC.PhysiciansOffice), self.edition)

        def check(source, role, target):
            self.assertEqual(source.get(role), target.get('id'))
            self.assertIn((URIRef(source.attrib['id']), SC[role], URIRef(target.attrib['id'])), self.edition)

        check(person, 'owns', office)
        check(person, 'practicesAt', office)
        check(office, 'owner', person)
        videos = knowledge.findall('videos/video')
        self.assertTrue(videos)
        self.assertCountEqual([URIRef(v.attrib['id']) for v in videos],
                              self.edition.subjects(RDF.type, SC.VideoObject))
        for video in videos:
            for role in ('creator', 'publisher', 'copyrightHolder'):
                check(video, role, person)

        index = json.loads((DIST / 'linkset.json').read_bytes())['linkset']
        dataset, = [row for row in index if row['anchor'] == pages.DATASET]
        for role in ('author', 'creator', 'publisher', 'mainEntity'):
            key = 'author' if role == 'author' else str(SC[role])
            targets = [URIRef(link['href']) for link in dataset[key]]
            self.assertEqual(targets, [DOC])
            self.assertCountEqual(targets, self.edition.objects(URIRef(pages.DATASET), SC[role]))

    def test_localized_names_and_link_targets_on_each_public_page(self):
        for name in ALIASES:
            self.assertIn((DOC, SC.alternateName, Literal(name)), self.edition)
        public = pages.sitemap(DIST)
        seen = set()
        for file in DIST.rglob('*.html'):
            url = pages.ORIGIN + pages.route(file.relative_to(DIST))
            if url not in public:
                continue
            seen.add(url)
            with self.subTest(url=url):
                doc = pages.load_page(file)
                facts = list(claim_edges.statements(doc, url))
                expanded = [v for _, p, _, v, _ in facts if p == str(PROV.wasAttributedTo)]
                direct = [v for data in pages.active_documents(doc) for v in displayed_credits(data)]
                self.assertCountEqual(direct, expanded)
                people = {s for s, p, _, v, _ in facts if p == claim_edges.RDF_TYPE and
                          claim_edges.schema_key(v) in ('Person', 'IndividualPhysician', 'PhysiciansOffice')}
                for name in ALIASES:
                    owners = {s for s, p, _, _, v in facts if s in people and v == name and
                              claim_edges.schema_key(p) in ('name', 'alternateName')}
                    self.assertEqual(owners, {str(DOC)})
                for s, p, kind, target, text in facts:
                    key = claim_edges.schema_key(p)
                    if key in ('additionalType', 'dayOfWeek', 'procedureType') and str(text).startswith('https://'):
                        self.assertEqual(kind, 'IRI', (s, key, text))
                        self.assertIn((URIRef(s), SC[key], URIRef(target)), self.edition)
                for person in people:
                    if str(person).startswith('https://orcid.org/'):
                        urls = {(k, o) for s, p, k, o, _ in facts
                                if s == person and claim_edges.schema_key(p) == 'url'}
                        self.assertIn(('IRI', person), urls)
                        self.assertIn((URIRef(person), SC.url, URIRef(person)), self.edition)
        self.assertEqual(seen, public)
