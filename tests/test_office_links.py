"""Follow the physician, office and booking channels in the published Microdata."""
import json
from collections import defaultdict
from pathlib import Path
import unittest
from urllib.parse import urljoin

from tools import claim_edges, microdata, pages
from tools.relationships import DOCTOR, HOME, labels, refs, subject_pages

DIST = Path(__file__).resolve().parents[1] / "dist"


def edges(doc, url):
    ids = {e.get("id"): e for e in doc.xpath("//*[@id]")}
    by_property = defaultdict(set)
    for scope in doc.xpath("//*[@itemscope]"):
        subject = urljoin(url, scope.get("itemid"))
        for key, element in microdata.properties(scope, ids):
            key = claim_edges.schema_key(key) or key
            by_property[subject, key].add(microdata.value(element, url))
    return by_property


class OfficeLinks(unittest.TestCase):
    def test_practice_and_contact(self):
        _, edition = pages.collect_nodes([json.loads((DIST / "graph.jsonld").read_bytes())], HOME)
        home_doc = pages.load_page(DIST / "index.html")
        _, home = pages.collect_nodes(pages.active_documents(home_doc), HOME)
        doctor = edition[DOCTOR]
        local = {pages.ORIGIN + pages.route(p.relative_to(DIST)): p for p in DIST.rglob("*.html")}
        seen = set()
        for office in refs(doctor, "owns") & refs(doctor, "practicesAt"):
            for url, page in subject_pages(edition, office).items():
                if url not in local or office not in refs(page, "mainEntity"):
                    continue
                with self.subTest(url=url):
                    doc = pages.load_page(local[url])
                    _, named = pages.collect_nodes(pages.active_documents(doc), url)
                    microdata.check(doc, url, named)
                    graph = edges(doc, url)
                    seen.update(pages.types(page))
                    for role in ("owns", "workLocation", "practicesAt"):
                        self.assertIn(office, graph[DOCTOR, role])
                    for role in ("owner", "founder"):
                        self.assertIn(DOCTOR, graph[office, role])
                    maps = refs(edition[office], "hasMap") & refs(edition[office], "sameAs")
                    links = {urljoin(url, href) for href in doc.xpath("//body//a/@href")}
                    self.assertTrue(maps & links & graph[office, "hasMap"] & graph[office, "sameAs"])
                    self.assertFalse(maps & graph[DOCTOR, "sameAs"])
                    self.check_office_identity(doc, url, office, edition, home, graph)
                    if "ContactPage" in pages.types(page):
                        self.check_channels(page, edition, graph)
        self.assertTrue({"MedicalWebPage", "ContactPage"} <= seen)

    def check_office_identity(self, doc, url, office, edition, home, graph):
        # Compare the expanded terms: a literal with the same spelling is not a URL link.
        terms = defaultdict(set)
        for subject, predicate, kind, term, value in claim_edges.statements(doc, url):
            if subject == office:
                key = claim_edges.schema_key(predicate)
                if key == "name":
                    self.assertEqual(kind, "literal")
                    terms[key].add((value, json.loads(term)[1] or ""))
                elif key == "url":
                    terms[key].add((kind, value))
        canonical = refs(edition[office], "url")
        self.assertEqual(len(canonical), 1)
        self.assertEqual(terms["url"], {("IRI", target) for target in canonical})
        self.assertFalse(graph[office, "url"])

        # A visible translation need not be a second primary name on a local page.
        # Keep those translations with their language tags in the home graph.
        text, _ = pages.text_view(doc)
        locale = doc.get("lang").lower()
        visible = {(name, tag) for name, tag in labels(edition[office], "name") if name in text}
        primary = {(name, tag) for name, tag in visible
                   if not tag or locale == tag or locale.startswith(tag + "-")}
        self.assertEqual(len(primary), 1)
        self.assertEqual(terms["name"], primary)
        self.assertEqual(graph[office, "name"], {name for name, _ in primary})
        self.assertLessEqual(visible, labels(home[office], "name"))

    def check_channels(self, page, edition, graph):
        for service in refs(page, "about"):
            source = edition[service]
            if "Service" not in pages.types(source):
                continue
            self.assertIn(service, graph[page["@id"], "about"])
            self.assertEqual(graph[service, "provider"], refs(source, "provider"))
            for channel in refs(source, "availableChannel"):
                self.assertIn(channel, graph[service, "availableChannel"])
                for key in ("serviceLocation", "servicePhone", "serviceUrl"):
                    self.assertEqual(graph[channel, key], refs(edition[channel], key))
