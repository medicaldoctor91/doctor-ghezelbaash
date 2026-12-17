"""A bibliographic check comments on one binding. It cannot inherit medical review."""
from copy import deepcopy
from pathlib import Path
import unittest

from tools import strict_json
from tools.evidence import DOCTOR, OA, ONT, SITE, index

DIST = Path(__file__).resolve().parents[1] / "dist"
PREFIX = SITE + "provenance.jsonld#source-scope-"
MECHANISMS = ("Dermal Fillers and Botulinum Toxin Products", "FDA-approved uses of dermal fillers")
# Match by answer and quote. A single answer can have several distinct sources
# or several excerpts from the same document.
TOPICS = {
    "botox-vs-filler-treatment-selection": ("بوتاکس برای کاهش حرکت", MECHANISMS),
    "botox-vs-filler-differences": ("بوتاکس حرکت عضله", MECHANISMS),
    "needle-free-filler-device-risk": ("کنترل دقیق عمق و مقدار", ("placement", "depth or dose")),
    "buttock-and-body-filler-safety": ("تایید مناسب ندارند", ("US FDA", "proportion", "Iran")),
    "filler-vision-loss-risk": ("معمولاً", ("fraction", "معمولاً")),
    "prp-hair-session-count-and-result-timeline": ("موهای تازه", ("shedding", "new hair", "days")),
}


class SourceScopeNotes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        graph = strict_json.loads((DIST / "provenance.jsonld").read_bytes())["@graph"]
        cls.provenance = index(graph, "@id")
        cls.notes = [n for n in graph if n["@id"].startswith(PREFIX)]

    def check_note(self, note):
        self.assertEqual(set(note), {"@id", "@type", "oa:motivatedBy", "oa:hasTarget", "oa:hasBody"})
        self.assertEqual(note["@type"], "oa:Annotation")
        self.assertEqual(note["oa:motivatedBy"], {"@id": OA + "commenting"})
        self.assertEqual(set(note["oa:hasTarget"]), {"@id"})
        binding = self.provenance[note["oa:hasTarget"]["@id"]]
        self.assertEqual(binding["@type"], OA + "Annotation")
        self.assertEqual(binding[ONT + "scope"], "specific-assertion-only")
        target = binding[OA + "hasTarget"]
        answer = target[OA + "hasSource"]["@id"].split("#answer-")[-1]
        self.assertIn(answer, TOPICS)
        phrase, limits = TOPICS[answer]
        self.assertIn(phrase, target[OA + "hasSelector"][OA + "exact"])
        body = note["oa:hasBody"]
        media = "http://purl.org/dc/elements/1.1/format"
        self.assertEqual(set(body), {"@id", "@type", "dcterms:source", media, "rdfs:label", "rdf:value"})
        self.assertEqual(body["@id"], note["@id"] + "-body")
        self.assertEqual(body["@type"], "oa:TextualBody")
        self.assertEqual(body[media], "text/plain")
        self.assertEqual(body["dcterms:source"], binding[OA + "hasBody"])
        self.assertIn("outside the physician", body["rdfs:label"]["@value"])
        self.assertEqual(body["rdf:value"]["@language"], "en")
        for limit in limits:
            self.assertIn(limit, body["rdf:value"]["@value"])
        return answer

    def test_technical_checks_reference_the_specific_source_and_excerpt(self):
        self.assertCountEqual([self.check_note(n) for n in self.notes], list(TOPICS))

    def test_reject_wrong_source_moved_target_lost_limit_and_borrowed_review(self):
        wrong = {"@id": SITE + "different-source"}
        original = self.notes[0]
        other = next(n for n in self.notes if n["oa:hasBody"]["dcterms:source"]
                     != original["oa:hasBody"]["dcterms:source"])
        for field, key, value in (
                ("oa:hasBody", "dcterms:source", wrong),
                ("oa:hasBody", "rdf:value", {"@value": "General support", "@language": "en"}),
                ("oa:hasBody", "dcterms:creator", {"@id": DOCTOR}),
                (None, "oa:hasTarget", other["oa:hasTarget"]),
                (None, "reviewedBy", {"@id": DOCTOR})):
            with self.subTest(key=key):
                bad = deepcopy(original)
                (bad[field] if field else bad)[key] = value
                with self.assertRaises(AssertionError):
                    self.check_note(bad)
