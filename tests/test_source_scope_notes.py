"""Match each source guide to an evidence binding and specific publisher passages."""
from copy import deepcopy
from pathlib import Path
import unittest

from tools import strict_json
from tools.evidence import DOCTOR, OA, ONT, SITE, index

DIST = Path(__file__).resolve().parents[1] / "dist"
DOCUMENT = SITE + "provenance.jsonld#"
PREFIX = DOCUMENT + "source-scope-"
FDA = "US Food and Drug Administration"
AAD = "American Academy of Dermatology"
CONSUMERS = "https://www.fda.gov/consumers/consumer-updates/dermal-filler-dos-and-donts-wrinkles-lips-and-more"
DEVICES = "https://www.fda.gov/medical-devices/aesthetic-cosmetic-devices/dermal-fillers-soft-tissue-fillers"
HAIR = "https://www.aad.org/public/diseases/hair-loss/treatment/diagnosis-treat"
PASSAGES = {
    "botulinum": (CONSUMERS, "Dermal Fillers and Botulinum Toxin Products", "keeping muscles from tightening"),
    "fullness": (CONSUMERS, "FDA-approved uses of dermal fillers", "Increasing fullness of lips, cheeks, chin"),
    "pressure": (CONSUMERS, "FDA warnings about unapproved fillers", "where filler will be placed"),
    "contouring": (CONSUMERS, "FDA warnings about unapproved fillers",
                   "injectable fillers for body contouring or enhancement"),
    "vision": (DEVICES, "Unintended injection into blood vessels",
               "vision abnormalities including blindness, and stroke"),
    "prp": (HAIR, "Platelet-rich plasma (PRP)",
            "Within the first few months of treatment, you may notice that you are losing less or minimal amounts of hair."),
}
MECHANISMS = ("Botulinum toxin and muscle contraction. Dermal fillers and volume.", ("botulinum", "fullness"))
# Validate the complete claim for each source, including jurisdiction, outcome
# and time window. Match against the corresponding portion of the actual answer.
TOPICS = {
    "botox-vs-filler-treatment-selection": ("بوتاکس برای کاهش حرکت", *MECHANISMS),
    "botox-vs-filler-differences": ("بوتاکس حرکت عضله", *MECHANISMS),
    "needle-free-filler-device-risk": ("کنترل دقیق عمق و مقدار",
        "Needle-free injectors, high pressure and control of filler placement.", ("pressure",)),
    "buttock-and-body-filler-safety": ("تایید مناسب ندارند",
        "US FDA approval status for injectable fillers used in body contouring.", ("contouring",)),
    "filler-vision-loss-risk": ("معمولاً",
        "Rare vascular complications of filler injection, including vision loss.", ("vision",)),
    "prp-hair-session-count-and-result-timeline": ("موهای تازه",
        "PRP and the potential reduction in hair shedding during the first few months.", ("prp",)),
}


def english(value):
    return {"@value": value, "@language": "en"}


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
        suffix = binding["@id"].rsplit("/evidence-", 1)[-1]
        self.assertRegex(suffix, r"^[0-9a-f]{64}$")
        self.assertEqual(note["@id"], PREFIX + suffix[:16])
        self.assertEqual(binding["@type"], OA + "Annotation")
        self.assertEqual(binding[ONT + "scope"], "specific-assertion-only")
        target = binding[OA + "hasTarget"]
        answer = target[OA + "hasSource"]["@id"].split("#answer-")[-1]
        self.assertIn(answer, TOPICS)
        phrase, claim, passages = TOPICS[answer]
        self.assertIn(phrase, target[OA + "hasSelector"][OA + "exact"])
        body = note["oa:hasBody"]
        media = "http://purl.org/dc/elements/1.1/format"
        self.assertEqual(set(body), {"@id", "@type", "dcterms:source", media, "rdfs:label", "rdf:value",
                                     "dcterms:references"})
        self.assertEqual(body["@id"], note["@id"] + "-body")
        self.assertEqual(body["@type"], "oa:TextualBody")
        self.assertEqual(body[media], "text/plain")
        self.assertEqual(body["dcterms:source"], binding[OA + "hasBody"])
        agency = AAD if body["dcterms:source"]["@id"] == HAIR else FDA
        self.assertEqual(body["rdfs:label"], english(agency + " · Source guide"))
        self.assertEqual(body["rdf:value"], english(claim))
        expected = []
        for key in passages:
            url, title, quote = PASSAGES[key]
            self.assertEqual(body["dcterms:source"], {"@id": url})
            expected.append({
                "@id": DOCUMENT + "passage-" + key,
                "@type": "oa:SpecificResource",
                "oa:hasSource": {"@id": url},
                "dcterms:title": english(title),
                "oa:hasSelector": {"@id": DOCUMENT + "quote-" + key,
                                   "@type": "oa:TextQuoteSelector", "oa:exact": quote},
            })
        self.assertCountEqual(body["dcterms:references"], expected)
        return answer

    def test_technical_checks_reference_the_specific_source_and_excerpt(self):
        self.assertCountEqual([self.check_note(n) for n in self.notes], list(TOPICS))

    def test_reject_lost_passage_misquotation_misattribution_and_broader_claim(self):
        for original in self.notes:
            for change in ("missing", "source", "selector", "credit", "claim", "heading", "duplicate"):
                with self.subTest(id=original["@id"], change=change):
                    bad = deepcopy(original)
                    body = bad["oa:hasBody"]
                    refs = body["dcterms:references"]
                    if change == "missing":
                        refs.pop()
                    elif change == "source":
                        refs[0]["oa:hasSource"]["@id"] = SITE
                    elif change == "selector":
                        refs[0]["oa:hasSelector"]["oa:exact"] += "!"
                    elif change == "credit":
                        refs[0]["reviewedBy"] = {"@id": DOCTOR}
                    elif change == "claim":
                        body["rdf:value"]["@value"] += " In every case."
                    elif change == "heading":
                        refs[0]["dcterms:title"]["@value"] = "General"
                    else:
                        refs.append(refs[0])
                    with self.assertRaises(AssertionError):
                        self.check_note(bad)

    def test_reject_wrong_source_moved_target_lost_limit_and_borrowed_review(self):
        wrong = {"@id": SITE + "different-source"}
        original = self.notes[0]
        self.check_note(original)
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
