"""Check each published answer against the physician's service catalogue."""
import json
from pathlib import Path
import unittest

from tools import pages
from tools.relationships import DOCTOR, HOME, refs


DIST = Path(__file__).resolve().parents[1] / "dist"
GUIDES = ("aesthetic-guide-ar-iq", "aesthetic-guide-ckb-iq", "aesthetic-guide-en")

# The new projections carry an explicit offer and a reverse link to each
# relevant answer. The pre-existing projections need not duplicate all offers.
REVIEWED = {
    **{slug: ("body-aesthetic-surgery", "buccal-fat-removal") for slug in GUIDES},
    "aesthetic-treatment-comparison": ("facial-and-lip-dermal-filler", "filler-nose", "rhinoplasty"),
    "aesthetic-treatment-selection": (
        "acne-scar-evaluation", "active-acne", "botulinum-toxin-aesthetic-treatment",
        "energy-based-skin-treatment", "facial-and-lip-dermal-filler",
        "jalupro-injectable-skin-treatment", "profhilo-injectable-skin-treatment",
        "punch-excision-acne-scar", "subcision", "submental-liposuction", "thread-lift",
    ),
    "botox": ("facial-and-lip-dermal-filler",),
    "chin-jawline-and-facial-contouring": (
        "autologous-fat-grafting", "body-thread-lift", "submental-injectable-lipolysis",
        "submental-liposuction", "thread-submental",
    ),
    "mesobotox-and-borderline-treatments": ("injectable-skin-booster",),
    "perioral-and-lip-botox": ("botox-lip-flip", "filler-lips"),
    "therapeutic-botox-indications": ("botulinum-toxin-aesthetic-treatment",),
    "thread-lift": ("thread-pcl", "thread-pdo", "thread-plla"),
}


class ServiceProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.facts = json.loads((DIST / "fact-map.json").read_bytes())["records"]
        edition = json.loads((DIST / "graph.jsonld").read_bytes())
        _, cls.full = pages.collect_nodes([edition], HOME)
        cls.graphs = {}
        for url in {fact["sourceUrl"] for fact in cls.facts}:
            doc = pages.load_page(DIST / (url.removeprefix(HOME) + ".html"))
            _, cls.graphs[url] = pages.collect_nodes(pages.active_documents(doc), url)

    def test_every_service_answer_has_the_canonical_provider_and_access_channel(self):
        # Derive the expected answer/service pairs independently, so a missing
        # annotation cannot hide a missing service in the page projection.
        expected = {
            (aid, key)
            for aid, node in self.full.items() if "Answer" in pages.types(node)
            for key in refs(node, "about") if "Service" in pages.types(self.full[key])
        }
        seen = set()
        for fact in self.facts:
            graph = self.graphs[fact["sourceUrl"]]
            aid = fact["answerId"]
            for rel in fact["serviceRelationships"]:
                if rel["relationship"] == "clinical-topic":
                    continue
                key = rel["conceptId"]
                with self.subTest(answer=aid, service=key):
                    self.assertEqual(rel["relationship"], "offered-service-topic")
                    self.assertEqual(rel["providerId"], DOCTOR)
                    self.assertEqual(fact["annotationApprovalStatus"], "physician-approved")
                    self.assertNotIn((aid, key), seen)
                    seen.add((aid, key))
                    self.assertIn(key, refs(graph[aid], "about"))
                    self.assertEqual(refs(graph[aid], "author"), {DOCTOR})
                    source, local = self.full[key], graph[key]
                    self.assertIn(aid, refs(source, "subjectOf"))
                    self.assertIn("Service", pages.types(local))
                    self.assertEqual(pages.types(local), pages.types(source))
                    self.assertEqual(refs(source, "provider"), {DOCTOR})
                    self.assertEqual(refs(local, "provider"), {DOCTOR})
                    # A provider relationship need not be an availableService
                    # declaration. Preserve the edition's exact distinction.
                    self.assertEqual(key in refs(graph[DOCTOR], "availableService"),
                                     key in refs(self.full[DOCTOR], "availableService"))
                    channels = refs(source, "availableChannel")
                    self.assertTrue(channels)
                    self.assertEqual(refs(local, "availableChannel"), channels)
                    for channel in channels:
                        places = refs(self.full[channel], "serviceLocation")
                        self.assertTrue(places)
                        self.assertEqual(refs(graph[channel], "serviceLocation"), places)
                        for projection in (graph, self.full):
                            self.assertIn("ServiceChannel", pages.types(projection[channel]))
                            self.assertIn(key, refs(projection[channel], "providesService"))
                            self.assertLessEqual(places, refs(projection[DOCTOR], "practicesAt"))
        self.assertSetEqual(seen, expected)

    def test_treatment_selection_offer_links_are_typed_iris(self):
        # The nested @id back-references on this heavily linked page made the
        # Google parser lose every detected item. Keep the same RDF edges.
        slug = "aesthetic-treatment-selection"
        doc = pages.load_page(DIST / (slug + ".html"))
        core, = (d for d in pages.active_documents(doc)
                 if any(n.get("@id") == DOCTOR for n in d.get("@graph", [])))
        physician, = (n for n in core["@graph"] if n.get("@id") == DOCTOR)
        mapping = core["@context"]
        self.assertIsInstance(mapping, list)
        self.assertEqual(mapping[0], "https://schema.org")
        terms = {k: v for block in mapping[1:] for k, v in block.items()}
        self.assertEqual(terms["makesOffer"], {"@id": "schema:makesOffer", "@type": "@id"})
        ids = physician["makesOffer"]
        self.assertTrue(ids and all(isinstance(v, str) and v.startswith(HOME) for v in ids))
        self.assertEqual(len(ids), len(set(ids)))
        offers = {node["@id"] for node in core["@graph"] if "Offer" in pages.types(node)
                  and refs(node, "offeredBy") == {DOCTOR}}
        self.assertSetEqual(set(ids), offers)

    def test_reviewed_offers_and_reverse_answer_links(self):
        for slug, services in REVIEWED.items():
            url = HOME + slug
            graph = self.graphs[url]
            for service in services:
                key = HOME + "procedure-" + service
                with self.subTest(url=url, service=key):
                    answers = {f["answerId"] for f in self.facts if f["sourceUrl"] == url
                               and key in refs(self.full[f["answerId"]], "about")}
                    self.assertTrue(answers)
                    subjects = refs(graph[key], "subjectOf")
                    self.assertLessEqual(answers, subjects)
                    self.assertLessEqual(subjects, refs(self.full[key], "subjectOf"))
                    offers = refs(self.full[key], "offers")
                    self.assertTrue(offers)
                    self.assertEqual(refs(graph[key], "offers"), offers)
                    for offer in offers:
                        for projection in (graph, self.full):
                            self.assertIn(offer, refs(projection[DOCTOR], "makesOffer"))
                            node = projection[offer]
                            self.assertIn("Offer", pages.types(node))
                            self.assertEqual(refs(node, "offeredBy"), {DOCTOR})
                            self.assertEqual(refs(node, "itemOffered"), {key})
                        self.assertEqual(refs(graph[offer], "businessFunction"),
                                         refs(self.full[offer], "businessFunction"))

    def test_clinical_topics_do_not_inherit_service_claims(self):
        topic = HOME + "procedure-botulinum-toxin-chronic-migraine"
        service = HOME + "service-botulinum-toxin-chronic-migraine"
        guides = set()
        for fact in self.facts:
            url = fact["sourceUrl"]
            for rel in fact["serviceRelationships"]:
                if rel["relationship"] != "clinical-topic":
                    continue
                key = rel["conceptId"]
                with self.subTest(answer=fact["answerId"], topic=key):
                    self.assertNotIn("providerId", rel)
                    for graph in (self.graphs[url], self.full):
                        self.assertIn(key, refs(graph[fact["answerId"]], "about"))
                        self.assertNotIn("Service", pages.types(graph[key]))
                        for field in ("provider", "availableChannel", "offers"):
                            self.assertFalse(refs(graph[key], field))
                        # The full edition lists medical therapies separately
                        # from commercial Service identifiers. Neither a
                        # local nor a canonical Offer may target this topic.
                        self.assertFalse(any(key in refs(node, "itemOffered")
                                             for node in graph.values() if "Offer" in pages.types(node)))
                        if key == topic:
                            self.assertIn(service, refs(graph[fact["answerId"]], "about"))
                            self.assertEqual(refs(graph[service], "provider"), {DOCTOR})
                    if key == topic:
                        guides.add(url)
        self.assertLessEqual({HOME + slug for slug in GUIDES}, guides)
