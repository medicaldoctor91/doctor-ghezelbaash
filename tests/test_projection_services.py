"""Guard physician attribution on reviewed, patient-visible service topics."""
import json
from pathlib import Path
import unittest

from tools import pages
from tools.relationships import DOCTOR, HOME, refs

DIST = Path(__file__).resolve().parents[1] / "dist"

# These are reviewed projections, not an instruction to advertise every
# procedure mentioned by a question. Keep programmatic checks independent
# from the physician's assessment of which services belong on which page.
REVIEWED = {
    "acne-pigmentation-and-scars": ("acne-scar-evaluation", "melasma-treatment", "pigmentation"),
    "chin-jawline-and-facial-contouring": ("body-dermal-filler", "gluteal-body-filler"),
    "hair-loss": ("hair-mesotherapy", "platelet-rich-plasma-hair-treatment"),
    "jalupro-and-profhilo": ("injectable-skin-booster",),
    "skin-rejuvenation": ("injectable-skin-booster",),
    **{"aesthetic-guide-" + lang: ("facial-and-lip-dermal-filler",)
       for lang in ("ar-iq", "ckb-iq", "en")},
}


class ProjectedProviders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = json.loads((DIST / "graph.jsonld").read_bytes())
        _, cls.graph = pages.collect_nodes([source], HOME)
        cls.answers = json.loads((DIST / "fact-map.json").read_bytes())["records"]

    def test_focused_services_keep_their_provider_and_channel(self):
        for slug, services in REVIEWED.items():
            url = HOME + slug
            doc = pages.load_page(DIST / (slug + ".html"))
            _, named = pages.collect_nodes(pages.active_documents(doc), url)
            records = [q for q in self.answers if q["sourceUrl"] == url]
            for suffix in services:
                key = HOME + "procedure-" + suffix
                with self.subTest(page=slug, service=suffix):
                    self.assertIn("Service", pages.types(named[key]))
                    self.assertEqual(pages.types(named[key]), pages.types(self.graph[key]))
                    for graph in (self.graph, named):
                        self.assertEqual(refs(graph[key], "provider"), {DOCTOR})
                        self.assertIn(key, refs(graph[DOCTOR], "availableService"))
                    channels = refs(self.graph[key], "availableChannel")
                    self.assertTrue(channels)
                    self.assertEqual(refs(named[key], "availableChannel"), channels)
                    for channel in channels:
                        self.assertIn(key, refs(named[channel], "providesService"))
                        locations = refs(self.graph[channel], "serviceLocation")
                        self.assertTrue(locations <= refs(named[DOCTOR], "practicesAt"))
                        self.assertEqual(refs(named[channel], "serviceLocation"), locations)
                    support = [
                        q for q in records if any(
                            rel["conceptId"] == key and rel["relationship"] == "offered-service-topic"
                            and rel.get("providerId") == DOCTOR for rel in q["serviceRelationships"])
                    ]
                    self.assertTrue(support)
                    for q in support:
                        self.assertEqual(q["annotationApprovalStatus"], "physician-approved")
                        self.assertIn(key, refs(named[q["answerId"]], "about"))
                        self.assertEqual(refs(named[q["answerId"]], "author"), {DOCTOR})
                        paragraph = doc.get_element_by_id(q["answerId"].split("#", 1)[1])
                        self.assertEqual(pages.compact(paragraph.text_content()), pages.compact(q["answer"]))

    def test_distinguish_migraine_topic_from_service_in_localized_answers(self):
        # The medical therapy and the service through which it is provided have
        # separate identifiers, even when mentioned in the same answer.
        for lang in ("ar-iq", "ckb-iq", "en"):
            slug = "aesthetic-guide-" + lang
            doc = pages.load_page(DIST / (slug + ".html"))
            _, named = pages.collect_nodes(pages.active_documents(doc), HOME + slug)
            with self.subTest(lang=lang):
                topic = named[HOME + "procedure-botulinum-toxin-chronic-migraine"]
                service = named[HOME + "service-botulinum-toxin-chronic-migraine"]
                self.assertNotIn("Service", pages.types(topic))
                self.assertFalse(refs(topic, "provider"))
                self.assertEqual(refs(service, "provider"), {DOCTOR})
