"""Treat the confirmed service roster, website delivery and surgery boundary independently."""
import unittest
from collections import defaultdict
from copy import deepcopy
from pathlib import Path

from pyshacl import validate
from rdflib import RDF, URIRef
from rdflib.namespace import DCTERMS

from tests import physician_directory as directory
from tests.physician_directory import CHANNEL, OFFICE, ROSTER, SURGERY, THERAPY, VISIT
from tools import claim_edges, pages, semantic
from tools.relationships import DOCTOR, HOME, refs

DIST = Path(__file__).resolve().parents[1] / "dist"
SC, DOC = semantic.SC, semantic.DOC
DENIED = {HOME + "procedure-" + suffix for suffix in (
    "rhinoplasty", "neck-lift", "facelift", "body-aesthetic-surgery",
    "autologous-fat-grafting", "cryolipolysis-localized-fat-reduction")}
VISIT_URL = HOME + "aesthetic-medical-consultation"
REMOTE = HOME + "free-online-aesthetic-initial-consultation"


def resource_graph(doc, url):
    edges = defaultdict(set)
    for s, p, kind, value, _ in claim_edges.statements(doc, url):
        if kind == "IRI":
            key = claim_edges.schema_key(p)
            edges[s, key or p].add(value)
    return edges


def assert_route(edges, k):
    """Fail on a second provider, or a name string in place of a link."""
    pages.require(k in edges[DOCTOR, "availableService"], "Missing procedure")
    service = VISIT if k == THERAPY else k
    if k == THERAPY:
        pages.require(k in edges[service, str(DCTERMS.subject)], "Missing migraine topic")
        pages.require(not (edges[k, "provider"] or edges[k, "offers"] or
                           edges[k, "availableChannel"]), "Therapy turned into offer")
    pages.require(edges[service, "provider"] == {DOCTOR}, "Wrong provider")
    pages.require(edges[service, "availableChannel"] == {CHANNEL}, "Wrong channel")
    pages.require(service in edges[CHANNEL, "providesService"], "No reciprocal service")
    pages.require(edges[CHANNEL, "serviceLocation"] == {OFFICE}, "Wrong venue")
    pages.require(not edges[OFFICE, "availableService"] and not edges[OFFICE, "makesOffer"],
                  "Office given a clinical role")


class Directory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g = semantic.turtle(DIST, "graph.ttl")
        cls.shapes = semantic.turtle(DIST, "shapes.ttl")
        cls.public = pages.sitemap(DIST)
        cls.nodes = {}
        cls.docs = {}
        cls.edges = {}
        for url in cls.public:
            path = (url.removeprefix(HOME) or "index") + ".html"
            doc = pages.load_page(DIST / path)
            cls.docs[url] = doc
            cls.nodes[url] = pages.collect_nodes(pages.active_documents(doc), url)[1]
            cls.edges[url] = resource_graph(doc, url)

    def test_roster_and_landing_pages(self):
        self.assertEqual(len(directory.BASE["titles"]), len(ROSTER))
        self.assertSetEqual(set(ROSTER), {str(s) for s in self.g.objects(DOC, SC.availableService)})
        self.assertFalse(set(ROSTER) & (DENIED | {VISIT, VISIT_URL, REMOTE}))
        self.assertTrue(SURGERY < set(ROSTER))
        self.assertEqual(len(SURGERY), 4)
        office = self.docs[OFFICE].get_element_by_id("clinical-services")
        self.assertCountEqual(office.xpath(".//a/@href"), [r["url"] for r in ROSTER.values()])
        self.assertEqual(len(office.xpath(".//a")), len(ROSTER))
        for k, r in ROSTER.items():
            dest = pages.ORIGIN + r["url"]
            page, _, fragment = dest.partition("#")
            with self.subTest(procedure=k):
                self.assertIn(page, self.public)
                if fragment:
                    self.assertEqual(len(self.docs[page].xpath("//*[@id=$id]", id=fragment)), 1)
                self.assertEqual({str(v) for v in self.g.objects(URIRef(k), SC.url)}, {dest})
                self.assertEqual(r["primary"], not any(str(v) in ROSTER for v in
                                                       self.g.objects(URIRef(k), DCTERMS.isPartOf)))
                self.assertIn(r["name"], office.text_content())
                for u in (OFFICE, page):
                    assert_route(self.edges[u], k)
                    self.assertEqual(refs(self.nodes[u][k], "url"), {dest})
                    self.assertIn(r["name"], refs(self.nodes[u][k], "name"))
                    self.assertIn(r["name"], self.docs[u].xpath("//main")[0].text_content())

    def test_two_profile_subjects_and_exact_local_scope(self):
        self.assertEqual(self.edges[HOME][HOME + "webpage", "mainEntity"], {DOCTOR})
        self.assertEqual(self.edges[OFFICE][OFFICE + "#webpage", "mainEntity"], {OFFICE})
        for url in self.public:
            with self.subTest(url=url):
                actual = self.edges[url]
                expected = directory.directory(url) | directory.legacy(url)
                self.assertEqual(actual[DOCTOR, "availableService"], expected)
                self.assertTrue(expected <= ROSTER.keys())
                self.assertFalse(actual[OFFICE, "availableService"] | actual[OFFICE, "makesOffer"])
                self.assertIn(OFFICE, actual[DOCTOR, "practicesAt"] & actual[DOCTOR, "owns"])
                self.assertIn(DOCTOR, actual[OFFICE, "owner"] & actual[OFFICE, "founder"])
                for k in directory.directory(url):
                    if url == HOME:
                        self.assertNotIn("Service", pages.types(self.nodes[url][k]))
                        self.assertIn(ROSTER[k]["name"], self.docs[url].get_element_by_id(
                            "clinical-fields").text_content())
                    else:
                        assert_route(actual, k)
        self.assertEqual(self.edges[HOME][DOCTOR, "availableService"], directory.directory(HOME))
        self.assertEqual(self.edges[OFFICE][DOCTOR, "availableService"], set(ROSTER))
        for service in (VISIT_URL, REMOTE):
            self.assertFalse(self.edges[OFFICE][service, "availableService"])

    def test_home_matches_the_visible_office_groups(self):
        block = self.docs[HOME].get_element_by_id("clinical-fields")
        self.assertEqual(block.xpath("./p/a/@href"),
                         [OFFICE.removeprefix(pages.ORIGIN) + "#clinical-services"])
        groups = block.xpath("./details/details")
        office = self.docs[OFFICE].get_element_by_id("clinical-services").xpath("./details")
        self.assertTrue(groups)
        self.assertEqual(len(office), len(groups))
        titles = []
        for left, right in zip(groups, office, strict=True):
            self.assertEqual(left.xpath("./summary/text()"), right.xpath("./summary/text()"))
            names = [li.text_content() for li in left.xpath("./ul/li")]
            self.assertTrue(names)
            self.assertEqual(names, [a.text_content() for a in right.xpath("./ul/li/a")])
            titles.extend(names)
        self.assertCountEqual(titles, [r["name"] for r in ROSTER.values()])

    def test_every_home_title_keeps_its_medical_type_and_persian_name(self):
        # The consultation offers retain their original role. Listings represent
        # care types. The provider/channel relationships remain on clinical pages.
        doc, = pages.active_documents(self.docs[HOME])
        self.assertEqual(doc["@context"]["@base"], HOME)
        person = doc["@graph"][0]["mainEntity"]
        self.assertEqual(person["@id"], DOCTOR)
        self.assertEqual(len(person["availableService"]), len(ROSTER))
        self.assertEqual(self.edges[HOME][DOCTOR, "availableService"], set(ROSTER))
        for k, row in ROSTER.items():
            with self.subTest(title=row["name"]):
                n = self.nodes[HOME][k]
                self.assertEqual(n["name"], {"@value": row["name"], "@language": "fa"})
                expected = pages.types(self.nodes[OFFICE][k]) - {"Service"}
                self.assertTrue(expected)
                self.assertEqual(pages.types(n), expected)
                self.assertTrue(all((URIRef(k), RDF.type, SC[kind]) in self.g for kind in expected))
                self.assertFalse(set(n).intersection(("offers", "availableChannel", "provider")))

    def test_relative_authorship_matches_the_full_edition(self):
        # Compact internal references must still resolve to the same physician.
        block = self.nodes[HOME][HOME + "webpage"]
        linked = refs(block, "hasPart")
        # Compare page references to the sitemap. The complete edition also
        # lists non-page parts, such as individual questions and data resources.
        self.assertEqual(linked, {u + "#webpage" for u in self.public if u != HOME})
        for k in linked:
            with self.subTest(page=k):
                self.assertIn((URIRef(HOME + "webpage"), SC.hasPart, URIRef(k)), self.g)
                self.assertIn((URIRef(k), SC.author, DOC), self.g)
                self.assertEqual(self.edges[HOME][k, "author"], {DOCTOR})
                parents = {str(v) for v in self.g.objects(URIRef(k), SC.isPartOf)}
                self.assertIn(HOME + "webpage", parents)
                self.assertEqual(self.edges[HOME][k, "isPartOf"],
                                 parents & {HOME + "webpage", OFFICE + "#webpage"})

    def test_missing_or_wrong_connection_is_rejected(self):
        service = HOME + "procedure-prp-under-eye"
        source = self.edges[OFFICE]
        assert_route(source, service)
        for node, field, wrong in (
                (DOCTOR, "availableService", source[DOCTOR, "availableService"] - {service}),
                (service, "provider", {DOCTOR, OFFICE}), (service, "provider", set()),
                (service, "availableChannel", {HOME + "online-consultation-channel"}),
                (CHANNEL, "serviceLocation", {DOCTOR}),
                (CHANNEL, "providesService", source[CHANNEL, "providesService"] - {service}),
                (OFFICE, "availableService", {service}), (OFFICE, "makesOffer", {service})):
            bad = deepcopy(source)
            bad[node, field] = wrong
            with self.subTest(node=node, property=field), self.assertRaises(ValueError):
                assert_route(bad, service)
        for node, field, wrong in ((THERAPY, "provider", {DOCTOR}), (VISIT, str(DCTERMS.subject), set())):
            bad = deepcopy(source)
            bad[node, field] = wrong
            with self.subTest(field=field), self.assertRaises(ValueError):
                assert_route(bad, THERAPY)

    def test_confirmed_surgery_boundary(self):
        # Restrict to these rules so a failure elsewhere cannot mask a bad test.
        rule = semantic.SITE["ConfirmedOfficeSurgeryShape"]
        ids = {URIRef(k) for k in SURGERY}
        self.assertTrue((rule, None, None) in self.shapes)
        def check(target, expected):
            good, _, report = validate(self.g, shacl_graph=self.shapes, use_shapes=[rule])
            self.assertEqual(good, expected, str(target) + str(report)[:500])
        check(ids, True)
        for s in ids:
            for triple in ((DOC, SC.availableService, s), (s, RDF.type, SC.SurgicalProcedure),
                           (s, SC.provider, DOC), (s, SC.availableChannel, URIRef(CHANNEL)),
                           (URIRef(CHANNEL), SC.providesService, s)):
                with self.subTest(triple=triple):
                    self.assertIn(triple, self.g)
                    self.g.remove(triple)
                    try:
                        check(s, False)
                    finally:
                        self.g.add(triple)
        for k in DENIED:
            triple = (DOC, SC.availableService, URIRef(k))
            self.assertNotIn(triple, self.g)
            self.g.add(triple)
            try:
                ok, _, _ = validate(self.g, shacl_graph=self.shapes, focus_nodes=[URIRef(k)])
                self.assertFalse(ok, k)
            finally:
                self.g.remove(triple)
