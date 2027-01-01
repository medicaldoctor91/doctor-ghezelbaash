"""Read the educational outline independently of the service card and the full guide."""
from pathlib import Path
import unittest

from lxml import html

from tools import pages


DIST = Path(__file__).resolve().parents[1] / "dist"


def article(slug):
    doc = pages.load_page(DIST / (slug + ".html"))
    body, = doc.xpath("//main//article[contains(concat(' ', normalize-space(@class), ' '), ' medical-guide ')]")
    return body


class ClinicalArticleSections(unittest.TestCase):
    def test_risks_are_a_peer_of_contraindications(self):
        body = article("submental-liposuction-for-fat-dominant-fullness")
        previous = body.get_element_by_id("submental-liposuction-contraindications")
        risks = body.get_element_by_id("passage-aed40327e4e85b192951b69a")
        self.assertEqual((previous.tag, risks.tag), ("h2", "h2"))
        self.assertIn("عوارض", risks.text_content())
        first_risk = body.get_element_by_id("passage-2a627e25a9fc388e6752dc8b")
        self.assertEqual(first_risk.xpath("preceding::h2[1]"), [risks])

    def test_cheek_article_has_distinct_headings_for_origin_selection_and_risks(self):
        body = article("buccal-fat-removal-facial-fullness-assessment")
        headings = set()
        for key in ("a3865c4c93bf87e782087c5c", "7f550dc7044e529b47d1e079", "8fce2b531060745b766bb24b"):
            paragraph = body.get_element_by_id("passage-" + key)
            candidates = paragraph.xpath("preceding::h2[not(ancestor::aside)][1]")
            self.assertTrue(candidates, f"Missing educational heading before {paragraph.get('id')}")
            heading = candidates[0]
            self.assertIn(body, heading.iterancestors())
            text = pages.compact(heading.text_content())
            self.assertTrue(text)
            headings.add(text)
        self.assertEqual(len(headings), 3)

    def test_mesobotox_definition_is_consistent_outside_the_reviewed_answer(self):
        body = article("mesobotox-and-borderline-treatments")
        definition = body.get_element_by_id("passage-72667f5b4eebf99c7334c20e")
        answer = body.get_element_by_id("answer-mesobotox-vs-classic-botox")
        self.assertNotIn(answer, definition.iterancestors())
        text = " ".join(definition.text_content().split())
        self.assertNotIn("به مورد رقیق‌تر", text)
        for term in ("بوتولینوم توکسین", "مزوتراپی"):
            self.assertIn(term, text)
        home = pages.load_page(DIST / "index.html")
        path, = set(home.xpath('//meta[@name="guide-reader-resource"]/@content'))
        guide = html.document_fromstring(pages.local_json(DIST, path)["html"])
        for doc in (home, guide):
            self.assertTrue(any(" ".join(p.text_content().split()) == text for p in doc.xpath("//article//p")))
        for name in ("index.md", "llms-full.txt"):
            self.assertTrue(text in (DIST / name).read_text(encoding="utf-8"), name)
