"""Only the office URL may have the office as the subject of this profile."""
from pathlib import Path
import unittest

from pyshacl import validate
from rdflib import Graph, Namespace, RDF, URIRef

from tools import claim_edges, microdata, pages, semantic

ROOT = Path(__file__).resolve().parents[1] / "dist"
SC = Namespace("https://schema.org/")
SLUG = "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah"
OFFICE = URIRef(pages.ORIGIN + "/" + SLUG)
PROFILE = URIRef(str(OFFICE) + "#webpage")
DOCTOR = URIRef(pages.DOCTOR)
VISIT = URIRef(pages.ORIGIN + "/aesthetic-medical-consultation")
OFFER = URIRef(str(VISIT) + "-offer")
CHANNEL = URIRef(pages.ORIGIN + "/in-person-clinic-service-channel")
CONSULTATION = {
    (DOCTOR, SC.makesOffer, OFFER), (OFFER, SC.offeredBy, DOCTOR),
    (OFFER, SC.itemOffered, VISIT), (VISIT, SC.offers, OFFER),
    (VISIT, SC.provider, DOCTOR), (VISIT, SC.availableChannel, CHANNEL),
    (CHANNEL, SC.providesService, VISIT), (CHANNEL, SC.serviceLocation, OFFICE),
    (CHANNEL, SC.servicePhone, URIRef(pages.ORIGIN + "/online-consultation-contact-point")),
    (VISIT, SC.url, URIRef(pages.ORIGIN + "/diagnosis-before-aesthetic-treatment-selection")),
    (OFFER, SC.businessFunction, URIRef("http://purl.org/goodrelations/v1#ProvideService")),
    (VISIT, RDF.type, SC.Service), (OFFER, RDF.type, SC.Offer), (CHANNEL, RDF.type, SC.ServiceChannel),
    (PROFILE, SC.mainEntity, OFFICE), (OFFICE, SC.mainEntityOfPage, PROFILE),
}
RELATIONS = {
    (PROFILE, RDF.type, SC.ProfilePage), (PROFILE, RDF.type, SC.MedicalWebPage),
    (OFFICE, RDF.type, SC.PhysiciansOffice), (DOCTOR, RDF.type, SC.IndividualPhysician),
    (PROFILE, SC.mainEntity, OFFICE), (PROFILE, SC.about, OFFICE), (PROFILE, SC.about, DOCTOR),
    (OFFICE, SC.owner, DOCTOR), (OFFICE, SC.founder, DOCTOR),
    (DOCTOR, SC.owns, OFFICE), (DOCTOR, SC.practicesAt, OFFICE),
    (PROFILE, SC.publisher, DOCTOR), (PROFILE, SC.author, DOCTOR), (PROFILE, SC.reviewedBy, DOCTOR),
}


class OfficeProfile(unittest.TestCase):
    def check_consultation(self, data):
        self.assertFalse(CONSULTATION - data)
        for s, p, obj in CONSULTATION:
            if p not in (SC.makesOffer, SC.providesService, RDF.type):
                self.assertEqual({o for subject, key, o in data if (subject, key) == (s, p)}, {obj})
        self.assertFalse({(DOCTOR, SC.availableService, VISIT), (OFFICE, SC.makesOffer, OFFER),
                          (OFFICE, SC.parentOrganization, DOCTOR), (OFFICE, SC.employee, DOCTOR),
                          (DOCTOR, SC.worksFor, OFFICE), (DOCTOR, SC.sameAs, OFFICE),
                          (OFFICE, SC.sameAs, DOCTOR), (DOCTOR, SC.mainEntityOfPage, PROFILE)} & data)

    def test_graph_and_both_html_encodings(self):
        page = pages.load_page(ROOT / (SLUG + ".html"))
        url = str(OFFICE)
        def schema_term(iri):
            key = claim_edges.schema_key(iri)
            return SC[key] if key else URIRef(iri)

        triples = {(URIRef(s), schema_term(p), schema_term(v) if p == str(RDF.type) else URIRef(v))
                   for s, p, k, v, _ in claim_edges.statements(page, url)
                   if isinstance(s, str) and k == "IRI"}
        scopes = set()
        for item, key, props in claim_edges.microdata_scopes(page, url):
            subject = URIRef(key)
            for name in item.get("itemtype", "").split():
                scopes.add((subject, RDF.type, URIRef(name)))
            for prop, el in props:
                if microdata.is_link(el):
                    scopes.add((subject, SC[claim_edges.schema_key(prop) or prop],
                                URIRef(microdata.value(el, url))))
        for encoding, data in (("ld", triples), ("md", scopes)):
            with self.subTest(encoding=encoding):
                self.assertFalse(RELATIONS - data)
                self.assertEqual({o for s, p, o in data if (s, p) == (PROFILE, SC.mainEntity)}, {OFFICE})
                self.assertFalse({(OFFICE, RDF.type, SC.Person), (DOCTOR, RDF.type, SC.PhysiciansOffice),
                                  (DOCTOR, SC.mainEntityOfPage, PROFILE)} & data)
                self.check_consultation(data)
        edition = semantic.turtle(ROOT, "graph.ttl")
        clinical = {edge for s in (DOCTOR, OFFICE, PROFILE, VISIT, OFFER, CHANNEL)
                    for edge in edition.triples((s, None, None))}
        self.check_consultation(clinical)
        passage = page.get_element_by_id("passage-4083329581f6dc4792b54327")
        self.assertEqual(passage.xpath('./strong/a[text()="محور تصمیم درمان دکتر سعید قزلباش"]/@href'),
                         ["/saeed-ghezelbash-diagnostic-philosophy"])
        self.assertEqual(passage.xpath('./a[text()="معاینه"]/@href'),
                         ["/diagnosis-before-aesthetic-treatment-selection"])

    def test_consultation_chain_rejects_missing_and_competing_links(self):
        self.check_consultation(CONSULTATION)
        for edge in CONSULTATION:
            with self.subTest(missing=edge), self.assertRaises(AssertionError):
                self.check_consultation(CONSULTATION - {edge})
        for extra in ((OFFER, SC.offeredBy, OFFICE), (VISIT, SC.provider, OFFICE),
                      (CHANNEL, SC.serviceLocation, DOCTOR), (PROFILE, SC.mainEntity, DOCTOR),
                      (OFFER, SC.itemOffered, URIRef(pages.ORIGIN + "/free-online-aesthetic-initial-consultation")),
                      (DOCTOR, SC.availableService, VISIT), (OFFICE, SC.makesOffer, OFFER)):
            with self.subTest(extra=extra), self.assertRaises(AssertionError):
                self.check_consultation(CONSULTATION | {extra})

    def test_office_exception_cannot_mask_misattribution(self):
        edition = semantic.turtle(ROOT, "graph.ttl")
        shapes = semantic.turtle(ROOT, "shapes.ttl")
        data = Graph()
        for subject in (PROFILE, OFFICE, DOCTOR):
            for triple in edition.triples((subject, None, None)):
                data.add(triple)

        def accepted(focus=PROFILE):
            return validate(data, shacl_graph=shapes, focus_nodes=[focus])[0]

        self.assertTrue(accepted())
        for edge in (RELATIONS - {(DOCTOR, RDF.type, SC.IndividualPhysician)}) | {
                (OFFICE, SC.mainEntityOfPage, PROFILE), (PROFILE, SC.url, OFFICE)}:
            with self.subTest(edge=edge):
                self.assertIn(edge, data)
                data.remove(edge)
                self.assertFalse(accepted())
                data.add(edge)
        extra = (PROFILE, SC.mainEntity, DOCTOR)
        data.add(extra)
        self.assertFalse(accepted())
        data.remove((PROFILE, SC.mainEntity, OFFICE))
        self.assertFalse(accepted())
        data.remove(extra)
        other = URIRef(pages.ORIGIN + "/other#webpage")
        for p, obj in edition.predicate_objects(PROFILE):
            data.add((other, p, obj))
        data.add((OFFICE, SC.mainEntityOfPage, other))
        self.assertFalse(accepted(other))
