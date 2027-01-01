"""Check each published answer against the physician's service catalogue."""
import json
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from tests.inline_resources import inline_resources
from tests import physician_directory as directory
from tools import claim_edges, microdata, pages
from tools.relationships import DOCTOR, HOME, refs


DIST = Path(__file__).resolve().parents[1] / "dist"
GUIDES = ("aesthetic-guide-ar-iq", "aesthetic-guide-ckb-iq", "aesthetic-guide-en")
CHANNEL = HOME + "in-person-clinic-service-channel"
OFFICE = HOME + "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah"
PROVIDE = "http://purl.org/goodrelations/v1#ProvideService"

# Earlier answer-specific offers. An answer alone does not justify another offer.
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
    "mesobotox-and-borderline-treatments": ("mesobotox", "botulinum-toxin-aesthetic-treatment"),
    "perioral-and-lip-botox": ("botox-lip-flip", "filler-lips"),
    "therapeutic-botox-indications": ("botulinum-toxin-aesthetic-treatment",),
    "thread-lift": ("thread-pcl", "thread-pdo", "thread-plla"),
}

# Additional consultations supported by the article text. None of these
# decisions can add membership in the physician's availableService list.
CONTEXTUAL = {
    "botox-contraindications-and-precautions": {"service-botulinum-toxin-chronic-migraine"},
    "chin-jawline-and-facial-contouring": {"procedure-filler-chin"},
    "filler": {"procedure-autologous-fat-grafting", "procedure-body-dermal-filler",
               "procedure-gluteal-body-filler", "procedure-hyaluronic-acid-dermal-filler"},
    "skin-treatment-and-fat-grafting-aftercare": {"procedure-autologous-fat-grafting"},
    "submental-fat-and-neck-contour": {"procedure-submental-liposuction"},
}


def linked_edges(doc, url):
    """Keep resource links distinct from strings that merely look like URLs."""
    ld, md = defaultdict(set), defaultdict(set)
    for s, p, kind, value, _ in claim_edges.statements(doc, url):
        if kind == "IRI":
            ld[s, claim_edges.schema_key(p)].add(value)
    for subject, key, target in inline_resources(doc, url):
        md[subject, key].add(target)
    return ld, md


class ServiceProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.facts = json.loads((DIST / "fact-map.json").read_bytes())["records"]
        edition = json.loads((DIST / "graph.jsonld").read_bytes())
        _, cls.full = pages.collect_nodes([edition], HOME)
        cls.works = defaultdict(lambda: defaultdict(set))
        cls.articles = {s.removesuffix("#article") for s, n in cls.full.items()
                        if s.endswith("#article") and "Article" in pages.types(n)}
        for work, url in ([(u + "#article", u) for u in cls.articles]
                          + [(f["answerId"], f["sourceUrl"]) for f in cls.facts]):
            for key in refs(cls.full[work], "about"):
                if "Service" in pages.types(cls.full[key]):
                    cls.works[url][key].add(work)
        cls.graphs = {}
        for url in cls.articles | {fact["sourceUrl"] for fact in cls.facts}:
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
                    self.assertIn(aid, refs(local, "subjectOf"))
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

    def assert_service_scope(self, url, graph):
        slug, article = url.removeprefix(HOME), url + "#article"
        works = self.works[url]
        services = set(works)
        earlier = {HOME + "procedure-" + name for name in REVIEWED.get(slug, ())}
        if slug == "mesobotox-and-borderline-treatments":
            # The separately described booster is a mention, outside the comparison answer.
            booster = HOME + "procedure-injectable-skin-booster"
            services.add(booster)
            earlier.add(booster)
        # The service finder appears outside the signed article and answer
        # records. Its separate, bounded list confers no new offer or byline.
        services.update(directory.services(url))
        self.assertEqual({s for s, n in graph.items() if "Service" in pages.types(n)}, services)
        self.assertEqual(refs(graph[DOCTOR], "availableService"),
                         (services & refs(self.full[DOCTOR], "availableService"))
                         | ({directory.THERAPY} & directory.directory(url)))
        topics = {s for s in services if article in works.get(s, set())}
        contextual = {HOME + key for key in CONTEXTUAL.get(slug, ())}
        self.assertLessEqual(contextual, topics)
        offered = earlier | contextual | (topics & refs(graph[DOCTOR], "knowsAbout"))
        self.assertLessEqual(offered, services)
        offers = set()
        for key in services:
            targets = refs(graph[key], "subjectOf")
            self.assertLessEqual(targets, refs(self.full[key], "subjectOf") & graph.keys())
            expected = works.get(key, set())
            self.assertEqual({w for w in targets if pages.types(graph[w]) & {"Article", "Answer"}}, expected)
            for work in expected:
                self.assertTrue(work.startswith(url + "#"))
                for edition in (self.full, graph):
                    self.assertEqual(refs(edition[work], "author"), {DOCTOR})
                    self.assertIn(key, refs(edition[work], "about"))
            for edition in (self.full, graph):
                self.assertEqual(refs(edition[key], "provider"), {DOCTOR})
                self.assertEqual(refs(edition[key], "availableChannel"), {CHANNEL})
                self.assertEqual(refs(edition[CHANNEL], "serviceLocation"), {OFFICE})
                self.assertIn(key, refs(edition[CHANNEL], "providesService"))
            if key in offered:
                self.assert_offers(graph, key)
                offers.update(refs(graph[key], "offers"))
            else:
                self.assertFalse(refs(graph[key], "offers"))
        self.assertEqual(refs(graph[DOCTOR], "makesOffer"), offers)
        self.assertEqual({o for o, n in graph.items() if "Offer" in pages.types(n)}, offers)
        self.assertFalse(refs(graph[OFFICE], "makesOffer") & offers)
        if services:
            self.assertEqual(refs(graph[CHANNEL], "providesService"), services)
        return earlier

    def test_service_works_and_offers_resolve_to_their_own_resources(self):
        for url in sorted(self.articles):
            with self.subTest(page=url):
                graph = self.graphs[url]
                earlier = self.assert_service_scope(url, graph)
                if not self.works[url]:
                    continue
                doc = pages.load_page(DIST / (url.removeprefix(HOME) + ".html"))
                ld, md = linked_edges(doc, url)
                primary = refs(self.full[url + "#webpage"], "mainEntity")
                for key, works in self.works[url].items():
                    self.assertEqual(ld[key, "subjectOf"], refs(graph[key], "subjectOf"))
                    # Previously reviewed answer links can remain JSON-LD only.
                    embedded = works if key not in earlier else works & {url + "#article"}
                    if not embedded:
                        continue
                    for edges in (ld, md):
                        self.assertLessEqual(embedded, edges[key, "subjectOf"])
                        self.assertEqual(edges[key, "provider"], {DOCTOR})
                        self.assertEqual(edges[key, "availableChannel"], {CHANNEL})
                        self.assertIn(key, edges[CHANNEL, "providesService"])
                        self.assertEqual(edges[CHANNEL, "serviceLocation"], {OFFICE})
                    # A primary service and earlier offers already have their
                    # original JSON-LD chain. New offers have both encodings.
                    for edges in ((ld,) if key in primary | earlier else (ld, md)):
                        self.assertEqual(edges[key, "offers"], refs(graph[key], "offers"))
                        for offer in edges[key, "offers"]:
                            self.assertIn(offer, edges[DOCTOR, "makesOffer"])
                            self.assertEqual(edges[offer, "offeredBy"], {DOCTOR})
                            self.assertEqual(edges[offer, "itemOffered"], {key})
                            self.assertEqual(edges[offer, "businessFunction"], {PROVIDE})

    def test_reject_cross_page_answers_role_swaps_and_scope_inflation(self):
        url = HOME + "filler"
        key = HOME + "procedure-body-dermal-filler"
        graph = self.graphs[url]
        self.assert_service_scope(url, graph)
        offer, = refs(graph[key], "offers")
        works = self.works[url][key]
        answer = next(w for w in works if w != url + "#article")
        foreign = next(w for w in refs(self.full[key], "subjectOf")
                       if "#answer-" in w and not w.startswith(url + "#"))
        self.assertGreater(len(works), 1)
        for subject, field, values in (
                (key, "provider", {OFFICE}), (offer, "offeredBy", {OFFICE}),
                (key, "availableChannel", {HOME + "online-consultation-service-channel"}),
                (CHANNEL, "serviceLocation", {DOCTOR}), (key, "subjectOf", works - {answer}),
                (key, "subjectOf", works | {foreign}), (answer, "author", set()),
                (offer, "itemOffered", {HOME + "procedure-gluteal-body-filler"}),
                (DOCTOR, "makesOffer", refs(graph[DOCTOR], "makesOffer") - {offer})):
            broken = deepcopy(graph)
            broken[subject][field] = [{"@id": item} for item in values]
            with self.subTest(node=subject, field=field), self.assertRaises(AssertionError):
                self.assert_service_scope(url, broken)
        for slug, concept in (("chin-jawline-and-facial-contouring", key),
                              ("hand-rejuvenation", HOME + "procedure-hand-fat-grafting"),
                              ("prp-for-skin-and-hair", HOME + "procedure-prp-under-eye")):
            broken = deepcopy(self.graphs[HOME + slug])
            self.assertFalse(refs(broken[concept], "offers"))
            broken[concept]["offers"] = self.full[concept]["offers"]
            with self.subTest(page=slug), self.assertRaises(AssertionError):
                self.assert_service_scope(HOME + slug, broken)

    def test_treatment_selection_offer_links_are_typed_iris(self):
        # The nested @id back-references on this heavily linked page made the
        # Google parser lose every detected item. Keep the same RDF edges.
        doc = pages.load_page(DIST / "aesthetic-treatment-selection.html")
        self.assert_selection_offers(doc)

    @staticmethod
    def offer_declarations(documents):
        return [(d, n) for d in documents for n in d.get("@graph", [])
                if n.get("@id") == DOCTOR and "makesOffer" in n]

    def assert_selection_offers(self, doc):
        # The URL can be a separate declaration of the same physician.
        # Only one declaration may supply the compact offer list.
        owners = self.offer_declarations(pages.active_documents(doc))
        self.assertEqual(len(owners), 1, "Expected one physician offer list")
        core, physician = owners[0]
        mapping = core["@context"]
        self.assertIsInstance(mapping, list)
        self.assertEqual(mapping[0], "https://schema.org")
        terms = {k: v for block in mapping[1:] for k, v in block.items()}
        self.assertEqual(terms["makesOffer"], {"@id": "schema:makesOffer", "@type": "@id"})
        ids = physician["makesOffer"]
        # JSON-LD 1.1 permits an explicit unordered set. Check the exact
        # compact member form as before and the independently expanded IRIs.
        if isinstance(ids, dict):
            self.assertEqual(set(ids), {"@set"}, "Expected a plain offer set")
            ids = ids["@set"]
        self.assertIsInstance(ids, list)
        self.assertTrue(ids and all(isinstance(v, str) and v.startswith(HOME) for v in ids),
                        "Offer references must be compact strings")
        self.assertEqual(len(ids), len(set(ids)))
        offers = {node["@id"] for node in core["@graph"] if "Offer" in pages.types(node)
                  and refs(node, "offeredBy") == {DOCTOR}}
        self.assertSetEqual(set(ids), offers)
        # A local context can override an apparently correct document context.
        expanded = {(kind, value) for subject, predicate, kind, value, _ in
                    claim_edges.statements(doc, HOME + "aesthetic-treatment-selection")
                    if subject == DOCTOR and claim_edges.schema_key(predicate) == "makesOffer"}
        self.assertSetEqual(expanded, {("IRI", offer) for offer in offers},
                            "Expanded physician offers must be IRIs")

    def test_selection_offer_regressions(self):
        for fault, expected in (("duplicate", "one physician offer list"),
                                ("nested", "compact strings"),
                                ("literal", "must be IRIs")):
            with self.subTest(fault=fault):
                doc = pages.load_page(DIST / "aesthetic-treatment-selection.html")
                docs = pages.active_documents(doc)
                (data, owner), = self.offer_declarations(docs)
                ids = owner["makesOffer"]
                if isinstance(ids, dict):
                    ids = ids["@set"]
                if fault == "duplicate":
                    data["@graph"].append({"@id": DOCTOR, "makesOffer": ids[:1]})
                elif fault == "nested":
                    ids[0] = {"@id": ids[0]}
                else:
                    owner["@context"] = {"makesOffer": {"@id": "schema:makesOffer",
                                                        "@type": "http://www.w3.org/2001/XMLSchema#string"}}
                with patch.object(pages, "active_documents", return_value=docs):
                    with self.assertRaisesRegex(AssertionError, expected):
                        self.assert_selection_offers(doc)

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
                    self.assert_offers(graph, key)

    def assert_offers(self, graph, key):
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
            self.assertEqual(refs(graph[offer], "businessFunction"), {PROVIDE})
            for field in ("price", "priceCurrency", "priceSpecification"):
                self.assertEqual(graph[offer].get(field), self.full[offer].get(field))

    def assert_comparison(self, graph):
        url = HOME + "mesobotox-and-borderline-treatments"
        pair = {url + "#" + role + "-mesobotox-vs-classic-botox" for role in ("question", "answer")}
        toxin = HOME + "procedure-botulinum-toxin-aesthetic-treatment"
        meso = HOME + "procedure-mesobotox"
        booster = HOME + "procedure-injectable-skin-booster"
        # The separate skin-booster discussion still needs its real offer.
        # Its presence does not make the comparison answer about that service.
        self.assert_offers(graph, booster)
        for projection in (graph, self.full):
            self.assertIn(booster, refs(projection[url + "#article"], "mentions"))
            self.assertFalse(pair & refs(projection[booster], "subjectOf"))
            for target in pair:
                self.assertEqual(refs(projection[target], "about"), {toxin, meso})
            for key in (toxin, meso):
                self.assertLessEqual(pair, refs(projection[key], "subjectOf"))
        self.assertEqual(refs(self.full[meso], "dcterms:isPartOf"), {toxin})
        self.assertIn(meso, refs(self.full[toxin], "dcterms:hasPart"))
        self.assertNotIn(meso, refs(self.full[booster], "dcterms:hasPart"))

    def test_mesobotox_comparison_and_distinct_skin_booster_mention(self):
        url = HOME + "mesobotox-and-borderline-treatments"
        graph = self.graphs[url]
        self.assert_comparison(graph)
        booster = HOME + "procedure-injectable-skin-booster"
        answer = url + "#answer-mesobotox-vs-classic-botox"
        for key, prop, bad_value in (
                (answer, "about", {"@id": booster}),
                (booster, "subjectOf", {"@id": answer}),
                (booster, "offers", []),
                (url + "#article", "mentions", [])):
            with self.subTest(node=key, field=prop):
                broken = deepcopy(graph)
                broken[key][prop] = bad_value
                with self.assertRaises(AssertionError):
                    self.assert_comparison(broken)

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
