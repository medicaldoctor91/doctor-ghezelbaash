"""Check discoverability and clinical attribution against the current editable dist."""
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit
import json
import unittest

from lxml import html


class ReaderAttribution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1] / "dist"
        cls.facts = json.loads((root / "fact-map.json").read_bytes())["records"]
        cls.docs = {("/" if f.name == "index.html" else "/" + f.stem):
                    html.document_fromstring(f.read_text(encoding="utf-8"))
                    for f in root.glob("*.html")}
        resource, = cls.docs["/"].xpath('//meta[@name="guide-reader-resource"]/@content')
        guide = json.loads((root / resource.lstrip("/")).read_bytes())
        cls.docs["deferred"] = html.document_fromstring(guide["html"])

        cls.ids, cls.notes = defaultdict(list), defaultdict(list)
        for key, doc in cls.docs.items():
            for node in doc.xpath('//*[@id]'):
                cls.ids[key, node.get("id")].append(node)
            for note in doc.xpath('//aside[@data-sources-for]'):
                cls.notes[key, note.get("data-sources-for")].append(note)

    def test_native_question_targets_and_scoped_references(self):
        for fact in self.facts:
            page = urlsplit(fact["htmlUrl"]).path
            qid = urlsplit(fact["questionId"]).fragment
            aid = urlsplit(fact["answerId"]).fragment
            supported = Counter(b["sourceId"] for b in fact["evidenceBindings"]
                                if b["evidenceKind"] == "clinical-content"
                                and b["reviewStatus"] == "physician-reviewed"
                                and b["scope"] == "specific-assertion-only"
                                and b["supportedText"] in fact["answer"])
            for key in (page, "/", "deferred"):
                with self.subTest(page=key, question=qid):
                    heading, = self.ids[key, fact["htmlId"]]
                    target, = self.ids[key, qid]
                    self.assertIn(heading, target.iterancestors())
                    answer, = self.ids[key, aid]
                    self.assertEqual(answer.text_content(), fact["answer"])
                    notes = self.notes[key, aid]
                    self.assertEqual(len(notes), int(bool(supported)))
                    if supported:
                        note, = notes
                        self.assertEqual(note.getprevious(), answer)
                        self.assertEqual(Counter(note.xpath('.//a/@href')), supported)
                        for link in note.xpath(".//a"):
                            self.assertTrue(link.text_content().strip())

    def test_clinical_headings_do_not_lead_to_generic_social_feeds(self):
        for key, doc in self.docs.items():
            for url in doc.xpath('//main//*[self::h2 or self::h3 or self::h4 or self::h5]//a/@href'):
                ref = urlsplit(url)
                if ref.hostname in ("instagram.com", "www.instagram.com"):
                    self.assertNotIn(ref.path.rstrip("/"), ("/doctor.ghezelbaash", "/doctor.ghezelbaash/reels"),
                                     (key, url))

    def test_language_shortcuts_reach_the_declared_guide(self):
        for key in ("/", "deferred"):
            nav = self.docs[key].xpath('//header//nav[@class="hero-languages"]/a')
            self.assertTrue(nav)
            for link in nav:
                target = self.docs[link.get("href")]
                self.assertEqual(link.get("hreflang"), target.get("lang"))
                self.assertEqual(link.get("lang"), target.get("lang"))
                self.assertEqual(link.get("dir"), target.get("dir"))

    def test_local_return_control_and_archives(self):
        root = Path(__file__).resolve().parents[1] / "dist"
        for key, doc in self.docs.items():
            if key == "deferred" or not doc.xpath('//link[@rel="canonical"]'):
                continue
            with self.subTest(page=key):
                self.assertFalse(doc.xpath('//head//link[starts-with(@href,"/enrichment/")]'))
                if doc.xpath('//meta[@name="guide-reader-resource"]'):
                    self.assertEqual(doc.xpath('//a[@data-quick-actions-top]/@href'), ["#main-content"])
                    self.assertEqual(len(self.ids[key, "main-content"]), 1)
        headers = (root / "_headers").read_text()
        linkset = (root / "linkset.json").read_text()
        for archive in (root / "enrichment").glob("*.json*"):
            path = "/" + archive.relative_to(root).as_posix()
            self.assertIn(path, linkset)
            block = headers.split("\n" + path + "\n", 1)[1].split("\n\n", 1)[0]
            self.assertIn("X-Robots-Tag: noindex, follow", block)
