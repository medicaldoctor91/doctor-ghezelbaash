"""Catch identity loss between the full edition and its active homepage projection."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from lxml import html
from rdflib import Graph, Literal, RDF, URIRef

from tools.semantic import DOC, SC, check_profile

DIST = Path(__file__).resolve().parents[1] / 'dist'


def definitions(value):
    if isinstance(value, list):
        for item in value:
            yield from definitions(item)
    elif isinstance(value, dict):
        if '@id' in value and len(value) > 1:
            yield value
        for item in value.values():
            yield from definitions(item)


class HomeIdentifierCoverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main = Graph().parse(DIST / 'graph.ttl')
        document = html.fromstring((DIST / 'index.html').read_bytes())
        cls.profile = json.loads(document.xpath('//script[@id="canonical-entity-graph"]')[0].text)
        cls.office = next(office for office in cls.main.objects(DOC, SC.owns)
                          if (office, SC.owner, DOC) in cls.main
                          and (office, RDF.type, SC.PhysiciansOffice) in cls.main)
        cls.paper = next(paper for paper in cls.main.subjects(SC.author, DOC)
                         if (paper, RDF.type, SC.ScholarlyArticle) in cls.main)

    def markup(self, profile):
        return '<head><script type="application/ld+json">' + json.dumps(profile) + '</script></head>'

    def node(self, profile, ident):
        return next(node for node in definitions(profile) if node['@id'] == str(ident))

    def test_shipped_projection_retains_identifiers(self):
        check_profile(self.main, self.markup(self.profile))

    def test_clinic_identifier_loss_is_rejected(self):
        profile = deepcopy(self.profile)
        self.node(profile, self.office)['identifier'].pop()
        with self.assertRaisesRegex(ValueError, 'Incomplete profile identifiers'):
            check_profile(self.main, self.markup(profile))

    def test_paper_identifier_loss_is_rejected(self):
        profile = deepcopy(self.profile)
        self.node(profile, self.paper)['identifier'].pop()
        with self.assertRaisesRegex(ValueError, 'Incomplete profile identifiers'):
            check_profile(self.main, self.markup(profile))

    def test_incomplete_identifier_definition_is_rejected(self):
        profile = deepcopy(self.profile)
        self.node(profile, self.office)['identifier'][-1].pop('value')
        with self.assertRaisesRegex(ValueError, 'Incomplete profile identifier'):
            check_profile(self.main, self.markup(profile))

    def test_a_supported_identifier_can_be_added_without_a_fixed_count(self):
        profile = deepcopy(self.profile)
        main = Graph()
        main += self.main
        identifier = URIRef('urn:test:additional-paper-identifier')
        main.add((self.paper, SC.identifier, identifier))
        main.add((identifier, RDF.type, SC.PropertyValue))
        main.add((identifier, SC.propertyID, Literal('Test registry')))
        main.add((identifier, SC.value, Literal('documented-example')))
        self.node(profile, self.paper)['identifier'].append({
            '@id': str(identifier), '@type': 'PropertyValue',
            'propertyID': 'Test registry', 'value': 'documented-example'})
        check_profile(main, self.markup(profile))


if __name__ == '__main__':
    unittest.main()
