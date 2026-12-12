"""Check page-local references against the rendered document and the scientific edition."""
import json
import unittest
from pathlib import Path
from urllib.parse import urljoin

from tools import pages


def targets(node, key):
    return {value.get("@id") if isinstance(value, dict) else value
            for value in pages.as_list(node.get(key, []))}


def check_delivery(service, named, edition):
    """An educational mention alone cannot establish a provider, channel or offer."""
    key = service["@id"]
    source = edition[key]
    provider = targets(source, "provider")
    pages.require(provider and targets(service, "provider") == provider, "wrong service provider")
    for channel in targets(service, "availableChannel"):
        pages.require(channel in targets(source, "availableChannel")
                      and key in targets(named[channel], "providesService")
                      and key in targets(edition[channel], "providesService"), "wrong service channel")
    for oid in targets(service, "offers"):
        offer = named[oid]
        pages.require(oid in targets(source, "offers")
                      and targets(offer, "itemOffered") == targets(edition[oid], "itemOffered") == {key}
                      and targets(offer, "offeredBy") == targets(edition[oid], "offeredBy") == provider
                      and all(oid in targets(named[person], "makesOffer") for person in provider),
                      "offer detached from service or provider")
        for attr in ("price", "priceCurrency"):
            pages.require(offer.get(attr) == edition[oid].get(attr), "unsupported price")


class InternalProjectionTests(unittest.TestCase):
    def test_content_links_and_service_scope(self):
        root = Path(__file__).resolve().parents[1] / "dist"
        source = json.loads((root / "graph.jsonld").read_bytes())
        edition = {node["@id"]: node for node in source["@graph"] if "@id" in node}
        for path in root.rglob("*.html"):
            url = pages.ORIGIN + pages.route(path.relative_to(root))
            if url == pages.ORIGIN + "/":
                continue
            with self.subTest(url=url):
                doc = pages.load_page(path)
                _, named = pages.collect_nodes(pages.active_documents(doc), url)
                links = {urljoin(url, href) for href in doc.xpath("//body//a/@href")}
                videos = {urljoin(url, src) for src in doc.xpath("//video/@src | //video//source/@src")}
                local = [p for p in named.values() if any(t.endswith("Page") for t in pages.types(p))
                         and url in targets(p, "url")]
                if not local:
                    continue  # Optional projections on utility routes are checked by pages.py.
                for page in local:
                    page_id = page["@id"]
                    for attr in ("relatedLink", "significantLink"):
                        self.assertLessEqual(targets(page, attr), links)
                    for key, item in named.items():
                        types = pages.types(item)
                        if "Question" in types:
                            self.assertIn(key, targets(page, "hasPart"))
                            self.assertIn(page_id, targets(item, "isPartOf"))
                            for aid in targets(item, "acceptedAnswer"):
                                self.assertEqual(targets(named[aid], "parentItem"), {key})
                        if "VideoObject" in types and targets(item, "contentUrl") & videos:
                            self.assertIn(key, targets(page, "video"))
                        if "Article" in types and url in targets(item, "url"):
                            self.assertIn(key, targets(page, "hasPart"))
                            self.assertIn(page_id, targets(item, "isPartOf"))
                            if key in targets(page, "mainEntity"):
                                self.assertIn(page_id, targets(item, "mainEntityOfPage"))
                        if "Service" in types and key in edition and "provider" in edition[key]:
                            check_delivery(item, named, edition)
                        if "CommunicateAction" in types or "ViewAction" in types:
                            if key in edition:
                                self.assertEqual(targets(item, "target"), targets(edition[key], "target"))
                                self.assertLessEqual(targets(item, "target"), links)
                        if "ProfilePage" in pages.types(page) and key in targets(page, "citation") and key in edition:
                            self.assertEqual(item.get("creativeWorkStatus"), edition[key].get("creativeWorkStatus"))
                            self.assertTrue((targets(item, "url") | targets(item, "sameAs")) & links)

    def test_same_size_offer_substitutions_fail(self):
        service = {"@id": "visit", "provider": "doctor", "offers": "consult"}
        offer = {"itemOffered": "visit", "offeredBy": "doctor"}
        source = {"visit": service, "consult": offer}
        named = {"doctor": {"makesOffer": "consult"}, "consult": offer}
        check_delivery(service, named, source)
        for change in ({"itemOffered": "other"}, {"offeredBy": "office"}, {"price": 0}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_delivery(service, {**named, "consult": {**offer, **change}}, source)
