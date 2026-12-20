"""Follow the physician's knowledge, biography and teaching links in delivered pages."""
from functools import lru_cache
from pathlib import Path
import unittest
from urllib.parse import urljoin

from tools import claim_edges, microdata, pages, strict_json
from tools.relationships import DOCTOR, HOME
from tests.test_section_redirects import section_rules

ROOT = Path(__file__).resolve().parents[1] / "dist"
BIO = HOME + "saeed-ghezelbash-research-education-and-clinical-decisions"
OFFICE = HOME + "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah"
CONTACT = HOME + "saeed-ghezelbash-clinic-contact-and-location"
TOXIN = HOME + "biomedical-concept-botulinum-toxin-a"


def resources(node, field):
    return {urljoin(HOME, v["@id"]) for v in pages.as_list(node.get(field, []))
            if isinstance(v, dict) and "@id" in v}


def destinations(doc, url):
    return {urljoin(url, a.get("href")) for a in doc.xpath(
        '//body//a[@href][not(ancestor-or-self::*[@hidden or @inert or '
        '@aria-hidden="true" or self::template or self::noscript])]')}


def inline(doc, url, subject, key):
    return {microdata.value(el, url) for _, s, props in claim_edges.microdata_scopes(doc, url)
            if s == subject for prop, el in props
            if (claim_edges.schema_key(prop) or prop) == key and microdata.is_link(el)}


@lru_cache(None)
def page(url):
    doc = pages.load_page(ROOT / ((url[len(HOME):] or "index") + ".html"))
    _, nodes = pages.collect_nodes(pages.active_documents(doc), url)
    return doc, nodes


def check_topics(linked, embedded, known, local):
    pages.require(linked and linked == embedded, "Missing or inconsistent knowledge terms")
    pages.require(linked <= known & local, "Topic outside physician or page scope")


class ClinicalConnections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = strict_json.loads((ROOT / "graph.jsonld").read_bytes())
        cls.edition = {urljoin(HOME, n["@id"]): n for n in source["@graph"]}
        cls.known = resources(cls.edition[DOCTOR], "knowsAbout")

    @classmethod
    def tearDownClass(cls):
        page.cache_clear()

    def test_authored_topics_are_local_and_supported_in_both_formats(self):
        for url in sorted(pages.sitemap(ROOT)):
            doc, nodes = page(url)
            article, webpage = url + "#article", url + "#webpage"
            if DOCTOR not in resources(nodes.get(article, {}), "author"):
                continue
            with self.subTest(page=url):
                self.assertEqual(resources(nodes[article], "author"), {DOCTOR})
                local = resources(nodes[article], "about") & resources(nodes[webpage], "about")
                published = resources(self.edition[article], "about") & resources(self.edition[webpage], "about")
                self.assertIn(BIO, destinations(doc, url))
                topics = resources(nodes[DOCTOR], "knowsAbout")
                check_topics(topics, inline(doc, url, DOCTOR, "knowsAbout"),
                             self.known, local & published & nodes.keys())
                self.assertFalse(topics & resources(nodes[OFFICE], "knowsAbout"))
                for subject in topics:
                    if "Service" in pages.types(nodes[subject]):
                        for edition in (nodes, self.edition):
                            self.assertEqual(resources(edition[subject], "provider"), {DOCTOR})

    def test_do_not_expand_an_educational_mention_into_unrelated_knowledge(self):
        for slug, term in (("hand-rejuvenation", "hand-fat-grafting"),
                           ("prp-for-skin-and-hair", "prp-under-eye"),
                           ("chin-jawline-and-facial-contouring", "filler-chin")):
            url, item = HOME + slug, HOME + "procedure-" + term
            doc, nodes = page(url)
            self.assertNotIn(item, resources(nodes[DOCTOR], "knowsAbout"))
            self.assertNotIn(item, inline(doc, url, DOCTOR, "knowsAbout"))

    def test_reject_missing_contradictory_and_out_of_scope_topics(self):
        url = HOME + "active-acne"
        doc, nodes = page(url)
        local = resources(nodes[url + "#article"], "about") & resources(nodes[url + "#webpage"], "about")
        topic = inline(doc, url, DOCTOR, "knowsAbout")
        check_topics(resources(nodes[DOCTOR], "knowsAbout"), topic, self.known, local)
        unrelated = {HOME + "procedure-thread-lift"}
        self.assertTrue(unrelated <= self.known and unrelated.isdisjoint(local))
        for ld, md, known in ((set(), set(), self.known), (topic, set(), self.known),
                              (unrelated, topic, self.known), (topic, topic, self.known - topic),
                              (unrelated, unrelated, self.known)):
            with self.subTest(ld=ld, md=md), self.assertRaises(ValueError):
                check_topics(ld, md, known, local)

    def test_biography_reachable_after_every_former_section_redirect(self):
        for url in {urljoin(HOME, dest.split("#")[0]) for _, dest, _, _ in section_rules()}:
            with self.subTest(page=url):
                self.assertIn(BIO, destinations(page(url)[0], url))

    def test_practice_and_booking_link_to_the_physician(self):
        _, bio = page(BIO)
        self.assertEqual(resources(bio[BIO + "#webpage"], "mainEntity"), {DOCTOR})
        self.assertIn(BIO + "#webpage", resources(self.edition[DOCTOR], "subjectOf"))
        for url in (OFFICE, CONTACT):
            doc, nodes = page(url)
            self.assertIn(BIO, destinations(doc, url))
            self.assertIn(BIO + "#webpage", resources(nodes[DOCTOR], "subjectOf"))
            self.assertIn(BIO + "#webpage", inline(doc, url, DOCTOR, "subjectOf"))
            self.assertEqual(nodes[BIO + "#webpage"]["url"], BIO)
            self.assertEqual(resources(nodes[BIO + "#webpage"], "author"), {DOCTOR})
            self.assertEqual(resources(nodes[url + "#webpage"], "mainEntity"), {OFFICE})
            self.assertNotIn(BIO + "#webpage", resources(nodes[OFFICE], "subjectOf"))
        office, _ = page(OFFICE)
        self.assertEqual(office.xpath('//p[@itemprop="about" and @itemid=$doctor]'
                                      '/span[@itemprop="name"]/a/@href', doctor=DOCTOR),
                         ["/#saeed-ghezelbash"])
        self.assertEqual(len(page(HOME)[0].xpath('//h1[@id="saeed-ghezelbash"]')), 1)

    def test_related_reading_preserves_the_work_and_its_status(self):
        biography, profile = page(BIO)
        for target in (HOME + "botox", HOME + "thread-lift-pre-treatment-assessment"):
            self.assertIn(target, destinations(biography, BIO))
            self.assertIn(target, inline(biography, BIO, BIO + "#webpage", "relatedLink"))
            self.assertIn(target, resources(profile[BIO + "#webpage"], "relatedLink"))
        for slug, work in (("botox", "botulinum-toxin-aesthetic-medicine"),
                           ("botox-pre-injection-clinical-assessment",
                            "facial-assessment-before-aesthetic-botulinum-toxin"),
                           ("botox-complications-longevity-and-aftercare",
                            "individualized-botulinum-toxin-focused-review")):
            url, key = HOME + slug, HOME + "wikiversity-" + work
            with self.subTest(page=url):
                doc, nodes = page(url)
                original = self.edition[key]
                target = original["url"]
                self.assertIn(target, destinations(biography, BIO))
                self.assertIn(target, destinations(doc, url))
                self.assertIn(target, inline(doc, url, url + "#webpage", "relatedLink"))
                self.assertIn(target, resources(nodes[url + "#webpage"], "relatedLink"))
                self.assertEqual(resources(nodes[key], "url"), {target})
                self.assertEqual(resources(nodes[key], "author"), {DOCTOR})
                self.assertEqual(resources(original, "author"), {DOCTOR})
                self.assertIn(TOXIN, resources(original, "about"))
                self.assertIn(TOXIN, resources(nodes[key], "about"))
                self.assertIn(key, resources(nodes[TOXIN], "subjectOf"))
                for field in ("creativeWorkStatus", "learningResourceType"):
                    self.assertEqual(nodes[key].get(field), original.get(field))
                    self.assertEqual(nodes[key].get(field), profile[key].get(field))
                self.assertFalse(doc.xpath('//*[@itemprop="acceptedAnswer"]//a[@href=$url]', url=target))
                self.assertFalse(any(key in resources(n, "citation") for n in nodes.values()))

    def test_clinical_topics_reach_the_recording_and_its_creator(self):
        for video in ("video-thread-lift-workshop", "video-subcision-technique",
                      "video-jalupro-vs-profhilo"):
            key = HOME + video
            recording = self.edition[key]
            watch = recording["url"]
            topics = resources(recording, "about") - {DOCTOR}
            self.assertTrue(topics and topics <= self.known)
            self.assertIn(key, resources(self.edition[DOCTOR], "subjectOf"))
            for url in sorted(pages.sitemap(ROOT)):
                doc, nodes = page(url)
                if url != watch:
                    article = nodes.get(url + "#article", {})
                    if not topics <= resources(article, "about"):
                        continue
                    self.assertIn(watch, destinations(doc, url))
                with self.subTest(page=url, video=video):
                    self.assertEqual(resources(nodes[key], "creator"), {DOCTOR})
                    self.assertIn(key, resources(nodes[DOCTOR], "subjectOf"))
                    self.assertIn(key, inline(doc, url, DOCTOR, "subjectOf"))
                    self.assertTrue(topics <= resources(nodes[DOCTOR], "knowsAbout"))
                    self.assertTrue(topics <= inline(doc, url, DOCTOR, "knowsAbout"))
                    self.assertEqual(resources(nodes[key], "about"), topics | {DOCTOR})
                    for topic in topics:
                        self.assertIn(key, resources(self.edition[topic], "subjectOf"))
                        self.assertIn(key, resources(nodes[topic], "subjectOf"))
                    if video == "video-thread-lift-workshop":
                        self.assertEqual(resources(nodes[key], "recordedAt"),
                                         resources(recording, "recordedAt"))
                        if url != watch:
                            self.assertNotIn("VideoObject", pages.types(nodes[key]))
