"""Check service scope, the home review disclosure and the licensing body's URL."""
from datetime import date
from pathlib import Path
import unittest
from urllib.parse import urljoin

from lxml import html
from rdflib.namespace import DCTERMS

from tools import pages, semantic, strict_json
from tools.relationships import DOCTOR, HOME, labels, refs

DIST = Path(__file__).resolve().parents[1] / "dist"
COUNCIL = HOME + "organization-iran-medical-council"
COUNCIL_URL = "https://www.irimc.org/"


def read_data(path):
    return strict_json.loads(path.read_text(encoding="utf-8"))


class ClinicalReviewAndScope(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = pages.load_page(DIST / "index.html")
        _, cls.graph = pages.collect_nodes([read_data(DIST / "graph.jsonld")], HOME)
        guide_path, = cls.home.xpath('//meta[@name="guide-reader-resource"]/@content')
        guide = read_data(DIST / guide_path.lstrip("/"))
        cls.reader = html.fromstring(guide["html"])
        metadata = read_data(DIST / guide["metadataPath"].lstrip("/"))
        _, cls.reader_graph = pages.collect_nodes([s["document"] for s in metadata["scripts"]], HOME)

    def test_scope_without_losing_providers_or_service_categories(self):
        graph = semantic.turtle(DIST, "graph.ttl")
        for child, parent in (
            ("filler-hand", "facial-and-lip-dermal-filler"),
            ("neck-dermal-filler", "facial-and-lip-dermal-filler"),
            ("submental-injectable-lipolysis", "body-aesthetic-surgery"),
        ):
            service = semantic.SITE["procedure-" + child]
            larger = semantic.SITE["procedure-" + parent]
            with self.subTest(service=child):
                self.assertNotIn((service, DCTERMS.isPartOf, larger), graph)
                self.assertNotIn((larger, DCTERMS.hasPart, service), graph)
                self.assertEqual(set(graph.objects(service, semantic.SC.provider)), {semantic.DOC})
                for field in ("category", "offers", "availableChannel"):
                    self.assertTrue(list(graph.objects(service, semantic.SC[field])), field)
        for name in ("filler-hand", "neck-dermal-filler"):
            self.assertIn((semantic.SITE["procedure-" + name], semantic.SC.category,
                           semantic.SITE["clinical-service-category-fillers"]), graph)
        for name, parent in (("prp-under-eye", "platelet-rich-plasma-skin-treatment"),
                             ("hand-fat-grafting", "autologous-fat-grafting")):
            self.assertIn((semantic.SITE["procedure-" + name], DCTERMS.isPartOf,
                           semantic.SITE["procedure-" + parent]), graph)

    def test_home_review_matches_the_page_in_both_views(self):
        reviewed = self.graph[HOME + "webpage"]
        self.assertEqual(refs(reviewed, "reviewedBy"), {DOCTOR})
        day, = refs(reviewed, "lastReviewed")
        names = {name for name, lang in labels(self.graph[DOCTOR], "name") if lang == "fa"}
        for view in (self.home, self.reader):
            anchor, = view.xpath('//a[.//time[@data-medical-review-date]]')
            self.assertEqual(urljoin(HOME, anchor.get("href")), HOME + "#medical-review-note")
            note, = view.xpath('//*[@id="medical-review-note"]')
            self.assertFalse(note.xpath('ancestor-or-self::*[@hidden or @inert or @aria-hidden="true"]'))
            self.assertEqual(anchor.xpath('.//time/@datetime'), [day])
            dates = note.xpath('.//time')
            self.assertEqual(len(dates), 1, 'The review note needs its own visible date')
            stamp, = dates
            self.assertEqual(stamp.get("datetime"), day)
            self.assertTrue(stamp.text_content().strip())
            self.assertIn(str(date.fromisoformat(day).year),
                          stamp.text_content().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")))
            self.assertIn("بازبینی پزشکی", note.text_content())
            self.assertTrue(any(name in note.text_content() for name in names))

    def test_council_and_personal_verification_are_distinct(self):
        self.assertEqual(refs(self.graph[COUNCIL], "url"), {COUNCIL_URL})
        self.assertEqual(refs(self.reader_graph[COUNCIL], "url"), {COUNCIL_URL})
        profile, = refs(self.graph[HOME + "identifier-person-irimc"], "url")
        self.assertTrue(profile.startswith("https://membersearch.irimc.org/member/profile?id="))
        self.assertEqual(refs(self.graph[HOME + "irimc-credential-167430"], "url"), {profile})
        self.assertIn(profile, refs(self.graph[DOCTOR], "sameAs"))
        for url in sorted(pages.sitemap(DIST)):
            with self.subTest(page=url):
                page = pages.load_page(DIST / ((url[len(HOME):] or "index") + ".html"))
                _, nodes = pages.collect_nodes(pages.active_documents(page), url)
                self.assertEqual(refs(nodes[COUNCIL], "url"), {COUNCIL_URL})
