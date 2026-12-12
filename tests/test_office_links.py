"""Follow the physician, office and booking channels in the published Microdata."""
import json
from collections import defaultdict
from pathlib import Path
import unittest
from urllib.parse import urljoin

from tools import microdata, pages
from tools.relationships import DOCTOR, HOME, refs, subject_pages

DIST = Path(__file__).resolve().parents[1] / "dist"


def edges(doc, url):
    ids = {e.get("id"): e for e in doc.xpath("//*[@id]")}
    by_property = defaultdict(set)
    for scope in doc.xpath("//*[@itemscope]"):
        subject = urljoin(url, scope.get("itemid"))
        for key, element in microdata.properties(scope, ids):
            by_property[subject, key].add(microdata.value(element, url))
    return by_property


class OfficeLinks(unittest.TestCase):
    def test_practice_and_contact(self):
        _, edition = pages.collect_nodes([json.loads((DIST / "graph.jsonld").read_bytes())], HOME)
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
                    text, _ = pages.text_view(doc)
                    for name in refs(edition[office], "name"):
                        if name in text:
                            self.assertIn(name, graph[office, "name"])
                    if "ContactPage" in pages.types(page):
                        self.check_channels(page, edition, graph)
        self.assertTrue({"MedicalWebPage", "ContactPage"} <= seen)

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
