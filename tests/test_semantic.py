"""Mutate the delivered graph in memory. No fixture writes to deployable files."""
import csv
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pyshacl import validate
from rdflib import Graph, Literal, RDF, URIRef
from rdflib.namespace import DCAT, DCTERMS, SH

from tools.compare_shapes import grow, swap
from tools.semantic import (DOC, SC, SITE, check_catalogs, check_embedded, csv_graph,
                            local_jsonld, service_lists)

DIST = Path(__file__).resolve().parents[1] / "dist"


class PublishedSemantics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g = Graph().parse(DIST / "graph.ttl")
        cls.shapes = Graph().parse(DIST / "shapes.ttl")

    def add(self, *triple):
        self.assertNotIn(triple, self.g)
        self.g.add(triple)
        self.addCleanup(self.g.remove, triple)

    def drop(self, *triple):
        self.assertIn(triple, self.g)
        self.g.remove(triple)
        self.addCleanup(self.g.add, triple)

    def check(self, good, *nodes):
        # Exercise the policy for the mutated entities, regardless of shape IDs.
        ok, report, details = validate(self.g, shacl_graph=self.shapes, focus_nodes=list(nodes))
        self.assertIsInstance(report, Graph, details[:1000])
        self.assertEqual(good, ok, details[:1000])

    def working_copy(self):
        original = self.g
        self.addCleanup(setattr, self, "g", original)
        self.g = Graph()
        self.g += original

    def test_json_lines_is_a_format_without_a_registered_media_type(self):
        # DCAT 3 sections 6.8.16–17. JSON Lines documents application/jsonl
        # as a convention. It has no IANA registration as of 2026-12-22.
        project = SITE["project-huggingface-dataset"]
        self.assertIn((project, RDF.type, DCAT.Distribution), self.g)
        self.assertIn((project, SC.encodingFormat, Literal("application/jsonl")), self.g)
        self.assertIn((project, DCTERMS["format"], URIRef("https://www.wikidata.org/entity/Q111841144")), self.g)
        self.assertIn((project, DCAT.mediaType,
                       URIRef("https://www.iana.org/assignments/media-types/application/json")), self.g)
        unregistered = URIRef("https://www.iana.org/assignments/media-types/application/jsonl")
        self.assertNotIn((None, None, unregistered), self.g)

    def test_coherent_clinical_service_and_offer_can_be_added(self):
        self.working_copy()
        service, offer = grow(self.g)
        check_catalogs(self.g)
        self.check(True, DOC, service, offer)

    def test_missing_provider_is_not_growth(self):
        service = next(self.g.objects(DOC, SC.makesOffer / SC.itemOffered))
        self.drop(service, SC.provider, DOC)
        self.check(False, service)

    def test_reassigned_offer_even_at_same_count(self):
        self.working_copy()
        left, right = swap(self.g)
        check_catalogs(self.g)
        self.check(False, left, right)

    def test_lost_reciprocal_physician_offer(self):
        offer = next(self.g.objects(DOC, SC.makesOffer))
        self.drop(DOC, SC.makesOffer, offer)
        self.check(False, DOC, offer)

    def test_third_party_service_does_not_imply_a_physician_offer(self):
        external = URIRef("urn:test:external")
        self.add(external, RDF.type, SC.Service)
        self.add(external, SC.name, Literal("Third-party test service"))
        self.add(external, SC.provider, URIRef("urn:test:third-party"))
        check_catalogs(self.g)
        self.check(True, external)

    def test_third_party_product_offer_is_not_a_personal_service(self):
        product = URIRef("urn:test:third-party-product")
        offer = URIRef("urn:test:third-party-offer")
        self.add(product, RDF.type, SC.Product)
        self.add(product, SC.offers, offer)
        self.add(offer, RDF.type, SC.Offer)
        self.add(offer, SC.itemOffered, product)
        self.add(offer, SC.offeredBy, URIRef("urn:test:third-party"))
        self.check(True, product, offer)

    def test_new_channel_requires_reciprocal_service(self):
        service = next(s for s in self.g.objects(DOC, SC.availableService)
                       if (s, RDF.type, SC.Service) in self.g)
        channel = URIRef("urn:test:new-channel")
        self.add(channel, RDF.type, SC.ServiceChannel)
        self.add(channel, SC.serviceLocation, self.g.value(DOC, SC.practicesAt))
        self.add(service, SC.availableChannel, channel)
        self.check(False, service)
        self.add(channel, SC.providesService, service)
        self.check(True, service, channel)

    def check_target_policy(self, good, target):
        # Evaluate all constraints targeting this identity without filtering
        # their nested value nodes out of pySHACL's validation scope.
        selected = list(self.shapes.subjects(SH.targetNode, target))
        self.assertTrue(selected)
        selected += [prop for node in selected for prop in self.shapes.objects(node, SH.property)
                     if isinstance(prop, URIRef)]
        ok, _, report = validate(self.g, shacl_graph=self.shapes, use_shapes=selected)
        self.assertEqual(good, ok, report[:1000])

    def test_new_profile_keeps_its_subject(self):
        page = SITE["test-new-profile"]
        self.add(page, RDF.type, SC.ProfilePage)
        self.add(page, SC.mainEntity, DOC)
        self.check(True, page)
        self.add(page, SC.mainEntity, SITE["someone-else"])
        self.check(False, page)

    def test_distinguish_practice_from_employer(self):
        self.add(DOC, SC.worksFor, URIRef("urn:test:independent-organization"))
        self.check_target_policy(True, DOC)
        clinic = next(c for c in self.g.objects(DOC, SC.practicesAt) if (DOC, SC.owns, c) in self.g)
        self.add(DOC, SC.worksFor, clinic)
        self.check_target_policy(False, DOC)

    def test_other_practitioner_does_not_become_this_physician(self):
        other, procedure = URIRef("urn:test:practitioner"), URIRef("urn:test:procedure")
        self.add(other, SC.availableService, procedure)
        self.add(procedure, RDF.type, SC.MedicalProcedure)
        self.add(procedure, SC.provider, other)
        self.check(True, procedure)

    def test_non_conflicting_identifiers_can_grow(self):
        organization = SITE["organization-iran-medical-council"]
        self.add(organization, SC.sameAs, URIRef("https://example.org/authority"))
        self.check_target_policy(True, organization)
        self.add(organization, SC.sameAs, URIRef("https://www.wikidata.org/entity/Q140287622"))
        self.check_target_policy(False, organization)

    def test_assessment_only_does_not_become_treatment(self):
        # Pick a declared exclusion without pinning a procedure slug or count.
        excluded = self.shapes.objects(None, SH["not"] / SH["in"])
        procedure = next(node for head in excluded for node in self.shapes.items(head)
                         if (node, SC.provider, DOC) in self.g)
        self.add(DOC, SC.availableService, procedure)
        self.check(False, procedure)

    def test_service_catalog_staleness(self):
        catalog = next(service_lists(self.g))
        self.drop(catalog, SC.itemListElement, next(self.g.objects(catalog, SC.itemListElement)))
        with self.assertRaises(ValueError):
            check_catalogs(self.g)

    def test_catalogs_can_move_or_split(self):
        g = Graph()
        for n in ("first", "second"):
            offer, service, catalog, listing = [
                URIRef(f"urn:test:{n}:{name}") for name in ("offer", "service", "catalog", "list")]
            g.add((DOC, SC.makesOffer, offer))
            g.add((offer, SC.itemOffered, service))
            g.add((service, RDF.type, SC.Service))
            g.add((DOC, SC.hasOfferCatalog, catalog))
            g.add((catalog, RDF.type, SC.OfferCatalog))
            g.add((catalog, SC.itemListElement, offer))
            g.add((listing, RDF.type, SC.ItemList))
            g.add((listing, DCTERMS.subject, DOC))
            g.add((listing, SC.itemListElement, service))
        check_catalogs(g)
        g.remove((DOC, SC.hasOfferCatalog, catalog))
        with self.assertRaisesRegex(ValueError, "Offer catalog"):
            check_catalogs(g)

    def test_identity_cannot_be_substituted(self):
        home = self.g.value(DOC, SC.mainEntityOfPage, any=False)
        self.add(home, SC.mainEntity, SITE["test-other"])
        self.check(False, home)

    def test_unlinked_evidence(self):
        source = SITE["test-evidence"]
        self.add(source, RDF.type, SITE["ontology/EvidenceSource"])
        self.add(source, SC.name, Literal("Unlinked test evidence"))
        self.check(False, source)

    def test_embedded_graph_matches_by_rdf_content(self):
        g = Graph()
        g.add((DOC, SC.name, Literal("Example")))
        data = g.serialize(format="json-ld")
        tag = f'<script id="new-name" type="application/ld+json; charset=UTF-8">{data}</script>'
        check_embedded(g, f"<head>{tag}</head>")
        lead = "<head></head><body><main><article><header><h1>Example</h1></header>"
        check_embedded(g, lead + tag + "</article></main></body>")
        for broken in (tag[:-1], tag * 2, "<template>" + tag + "</template>",
                       "</article></main><footer>" + tag + "</footer>",
                       tag.replace("Example", "Wrong subject")):
            with self.assertRaisesRegex(ValueError, "homepage graph"):
                check_embedded(g, lead + broken)
        for wrong in [tag.replace("Example", "Other"), tag * 2,
                      tag.replace("ld+json", "json"),
                      tag.replace("<script", '<script src="graph.jsonld"'),
                      f"<template>{tag}</template>", f"<noscript>{tag}</noscript>",
                      tag[:-9], "</head><body>" + tag]:
            with self.subTest(sample=wrong[:60]), self.assertRaisesRegex(ValueError, "homepage graph"):
                check_embedded(g, f"<head>{wrong}</head>")

    def test_profile_shortcuts_need_specific_support_in_the_release(self):
        page, image, paper = SITE.webpage, SITE.photo, SITE.paper
        g = Graph()
        base = [(DOC, SC.mainEntityOfPage, page), (page, RDF.type, SC.ProfilePage),
                (page, SC.mainEntity, DOC), (page, SC.url, URIRef(str(SITE))),
                (page, SC.description, Literal("Example")), (page, SC.primaryImageOfPage, image),
                (DOC, SC.image, image), (image, SC.contentUrl, SITE.jpg),
                (DOC, SITE["ontology/researchOutput"], paper), (paper, SC.author, DOC),
                (paper, RDF.type, SC.ScholarlyArticle)]
        for t in base:
            g.add(t)
        extras = {(DOC, SC.description, Literal("Example")), (DOC, SC.image, SITE.jpg),
                  (page, SC.mentions, paper)}
        def sample(items):
            embedded = Graph()
            for t in items:
                embedded.add(t)
            data = embedded.serialize(format="json-ld")
            return f'<head><script type="application/ld+json">{data}</script></head>'
        self.assertEqual(extras, check_embedded(g, sample(set(base) | extras)))
        for t in extras:
            with self.assertRaisesRegex(ValueError, "homepage graph"):
                check_embedded(g, sample(set(base) | extras | {(t[0], t[1], SITE.unrelated)}))
        with self.assertRaisesRegex(ValueError, "homepage graph"):
            check_embedded(g, sample(set(base[:-1]) | extras))

    def test_prohibit_context_downloads(self):
        for doc in ['{"@context":"https://example.org/"}',
                    '{"@context":{"@import":"https://example.org/"}}']:
            with self.assertRaises(ValueError):
                local_jsonld(doc, SITE)

    def test_csv_digest_and_duplicates(self):
        row = ["urn:s", "urn:p", "example", "literal", "", "en"]
        key = "sha256:" + sha256("\0".join(row).encode()).hexdigest()
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "facts.csv"
            with file.open("w", newline="") as fp:
                writer = csv.writer(fp)
                writer.writerow("row_id subject predicate object object_kind datatype language".split())
                writer.writerow([key, *row])
            self.assertEqual(len(csv_graph(file)), 1)
            with file.open("a", newline="") as fp:
                csv.writer(fp).writerow([key, *row])
            with self.assertRaisesRegex(ValueError, "row_id"):
                csv_graph(file)
            file.write_text(file.read_text().replace("example", "modified"))
            with self.assertRaisesRegex(ValueError, "row_id"):
                csv_graph(file)
