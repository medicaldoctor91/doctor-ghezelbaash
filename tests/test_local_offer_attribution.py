"""Verify the office directory against the confirmed roster, not an offer count."""
import unittest
from collections import defaultdict
from copy import deepcopy
from pathlib import Path

from tests.physician_directory import OFFICE, CHANNEL, THERAPY, services
from tools import claim_edges, pages, strict_json
from tools.relationships import HOME, DOCTOR, refs

DIST = Path(__file__).resolve().parents[1] / 'dist'
VISIT = HOME + 'aesthetic-medical-consultation'
REMOTE = HOME + 'free-online-aesthetic-initial-consultation'
IN_PERSON = services(OFFICE) | {VISIT}
FUNCTION = 'http://purl.org/goodrelations/v1#ProvideService'
CATALOG = HOME + 'physician-clinical-offer-catalog'
RDF_TYPE = claim_edges.RDF_TYPE


def inventory(url):
    doc = pages.load_page(DIST / ((url.removeprefix(HOME) or 'index') + '.html'))
    ids = defaultdict(set)
    for s, p, kind, v, _ in claim_edges.statements(doc, url):
        if kind != 'literal':
            key = claim_edges.schema_key(p) or p
            ids[s, key].add(claim_edges.schema_key(v) if p == RDF_TYPE else v)
    return ids


def expect(e, master):
    visit_offers = {s: next(iter(refs(master[s], 'offers'))) for s in IN_PERSON}
    offers = set(visit_offers.values())
    pages.require(len(offers) == len(IN_PERSON), 'An office offer is shared')
    pages.require(e[DOCTOR, 'makesOffer'] == offers and
                  {s for (s, p), t in e.items() if p == RDF_TYPE and 'Offer' in t} == offers,
                  'Unexpected or untyped office offer')
    pages.require(not e[OFFICE, 'makesOffer'] and not e[OFFICE, 'hasOfferCatalog']
                  and e[DOCTOR, 'hasOfferCatalog'] == {CATALOG}, 'Wrong catalog owner')
    pages.require(e[CHANNEL, 'serviceLocation'] == {OFFICE} and
                  e[CHANNEL, 'providesService'] == IN_PERSON, 'Mismatched channel')
    pages.require({s for (s, p), t in e.items() if p == 'availableAtOrFrom' and t} == offers,
                  'Wrong place scope')
    groups = refs(master[CATALOG], 'itemListElement')
    pages.require(e[CATALOG, 'itemListElement'] == groups, 'Category set changed')
    seen = []
    for group in groups:
        expected = {v['item']['@id'] for v in master[group]['itemListElement']} & (offers - {visit_offers[VISIT]})
        members = e[group, 'itemListElement']
        pages.require(len(members) == len(expected) and all(len(e[v, 'item']) == 1 for v in members)
                      and {k for v in members for k in e[v, 'item']} == expected, 'Incorrect catalog member')
        seen.extend(k for v in members for k in e[v, 'item'])
    pages.require(len(seen) == len(set(seen)) and set(seen) == offers - {visit_offers[VISIT]},
                  'Missing title or duplicate catalog member')
    for service, offer in visit_offers.items():
        pages.require(e[service, 'provider'] == e[offer, 'offeredBy'] == {DOCTOR}
                      and e[service, 'availableChannel'] == {CHANNEL}
                      and e[offer, 'availableAtOrFrom'] == {OFFICE}
                      and e[service, 'offers'] == {offer} and e[offer, 'itemOffered'] == {service}
                      and e[offer, 'businessFunction'] == {FUNCTION}, 'Broken offer ownership or access')
        pages.require(e[offer, 'url'] == refs(master[offer], 'url'), 'Lost or non-IRI offer URL')
    pages.require(not e[THERAPY, 'offers'], 'A therapy was substituted for its service')


class ClinicalOfferTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full = {n['@id']: n for n in strict_json.loads((DIST / 'graph.jsonld').read_bytes())['@graph']
                    if '@id' in n}
        cls.e = inventory(OFFICE)

    def test_edition_and_directory(self):
        expect(self.e, self.full)
        for service in (refs(self.full[o], 'itemOffered') for o in refs(self.full[DOCTOR], 'makesOffer')):
            self.assertEqual(len(service), 1)
            k, = service
            oid, = refs(self.full[k], 'offers')
            self.assertEqual(refs(self.full[oid], 'availableAtOrFrom'),
                             {OFFICE} if k in IN_PERSON else set())

    def test_home_preserves_consultation_distinction(self):
        h = inventory(HOME)
        self.assertEqual(h[DOCTOR, 'hasOfferCatalog'], {CATALOG})
        self.assertEqual(h[CATALOG, RDF_TYPE], {'OfferCatalog'})
        self.assertFalse(h[OFFICE, 'hasOfferCatalog'] or h[OFFICE, 'makesOffer'])
        for service in (VISIT, REMOTE):
            o, = refs(self.full[service], 'offers')
            self.assertIn(o, h[DOCTOR, 'makesOffer'])
            self.assertEqual(h[o, 'offeredBy'], {DOCTOR})
            self.assertEqual(h[o, 'businessFunction'], {FUNCTION})
            self.assertEqual(h[o, 'itemOffered'], {service})
            if service == REMOTE:
                self.assertFalse(h[o, 'availableAtOrFrom'])
        doctor = pages.collect_nodes(pages.active_documents(pages.load_page(DIST / 'index.html')), HOME)[1]
        remote, = refs(self.full[REMOTE], 'offers')
        in_person, = refs(self.full[VISIT], 'offers')
        self.assertEqual(doctor[remote]['price'], 0)
        self.assertEqual(doctor[remote]['priceCurrency'], 'IRR')
        self.assertNotIn('price', doctor[in_person])

    def test_complete_home_directory_matches_the_office(self):
        h = inventory(HOME)
        all_services = IN_PERSON | {REMOTE}
        offers = {next(iter(refs(self.full[x], 'offers'))) for x in all_services}
        self.assertEqual(len(offers), len(all_services))
        self.assertEqual(h[DOCTOR, 'makesOffer'], offers)
        self.assertEqual({x for (x, p), types in h.items() if p == RDF_TYPE and 'Offer' in types}, offers)
        self.assertEqual(h[CHANNEL, 'serviceLocation'], {OFFICE})
        self.assertEqual(h[CHANNEL, 'providesService'], IN_PERSON)
        self.assertEqual(h[DOCTOR, 'availableService'], self.e[DOCTOR, 'availableService'])
        self.assertEqual(h[DOCTOR, 'practicesAt'], {OFFICE})
        self.assertEqual(h[OFFICE, 'owner'], {DOCTOR})
        self.assertFalse(h[OFFICE, 'makesOffer'] or h[OFFICE, 'availableService'])
        for service in all_services:
            offer, = refs(self.full[service], 'offers')
            self.assertEqual(h[offer, 'itemOffered'], {service})
            self.assertEqual(h[offer, 'offeredBy'], {DOCTOR})
            self.assertEqual(h[offer, 'availableAtOrFrom'], {OFFICE} if service in IN_PERSON else set())
            self.assertEqual(h[offer, 'businessFunction'], {FUNCTION})
            self.assertEqual(h[offer, 'url'], refs(self.full[offer], 'url'))
            self.assertEqual(h[service, 'offers'], {offer})
            self.assertEqual(h[service, 'provider'], {DOCTOR})
            self.assertEqual(h[service, 'availableChannel'], refs(self.full[service], 'availableChannel'))
        self.assertFalse(h[THERAPY, 'offers'])
        self.assertEqual(h[CATALOG, 'itemListElement'], self.e[CATALOG, 'itemListElement'])
        for group in h[CATALOG, 'itemListElement']:
            def group_offers(data):
                return sorted(next(iter(data[b, 'item'])) for b in data[group, 'itemListElement'])
            self.assertEqual(group_offers(h), group_offers(self.e))

    def test_bad_examples_rejected(self):
        s = HOME + 'procedure-filler-hand'
        o, = refs(self.full[s], 'offers')
        other, = refs(self.full[REMOTE], 'offers')
        sample = next(iter(self.e[CATALOG, 'itemListElement']))
        row = next(iter(self.e[sample, 'itemListElement']))
        expect(self.e, self.full)
        for subject, key, bad in [
                (o, 'offeredBy', {OFFICE}), (s, 'provider', {DOCTOR, OFFICE}),
                (s, 'offers', {other}), (o, 'itemOffered', {THERAPY}),
                (o, 'availableAtOrFrom', {DOCTOR}), (other, 'availableAtOrFrom', {OFFICE}),
                (o, 'businessFunction', set()), (THERAPY, 'offers', {o}),
                (DOCTOR, 'makesOffer', (self.e[DOCTOR, 'makesOffer'] - {o}) | {other}),
                (DOCTOR, 'hasOfferCatalog', set()), (OFFICE, 'hasOfferCatalog', {CATALOG}),
                (row, 'item', {other}), (CHANNEL, 'serviceLocation', {DOCTOR})]:
            wrong = deepcopy(self.e)
            wrong[subject, key] = bad
            with self.subTest(subject=subject, key=key), self.assertRaises(ValueError):
                expect(wrong, self.full)

