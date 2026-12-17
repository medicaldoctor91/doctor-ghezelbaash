"""Check the distribution's answer projections against the underlying Q&A.

The retrieval source hash covers graph data and location. The answer and
passage hashes have their own scopes. Matching hashes between two exports
alone cannot establish that the underlying source is still the same.
"""
from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import unicodedata
import unittest
from urllib.parse import urljoin

from tools import pages, strict_json
from tools.evidence import index
from tools.relationships import DOCTOR, HOME, refs

DIST = Path(__file__).resolve().parents[1] / "dist"
CONCEPT_TYPES = {"MedicalProcedure", "SurgicalProcedure", "MedicalTherapy", "MedicalCondition",
                 "DiagnosticProcedure", "DefinedTerm", "Service", "skos:Concept"}


def canonical(value):
    """Restore the retrieval serialization's identifiers, terms and text."""
    if isinstance(value, list):
        return [canonical(v) for v in value]
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value.replace("\r\n", "\n").replace("\r", "\n")).strip()
    if not isinstance(value, dict):
        return value
    result = {}
    for key, item in value.items():
        if key == "@id":
            item = urljoin(HOME, item)
        elif key == "@type" and item == "xsd:date":
            item = "http://www.w3.org/2001/XMLSchema#date"
        elif key == "at":
            key = "prov:wasAttributedTo"
        if key in result:
            raise ValueError(f"Ambiguous retrieval field {key}")
        result[key] = canonical(item)
    return result


def digest(value, *, sort=False):
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=sort)
    return sha256(text.encode()).hexdigest()


def source_hash(fact, graph):
    return digest(canonical(dict(question=graph[fact["questionId"]], answer=graph[fact["answerId"]],
                                 sourceUrl=fact["sourceUrl"], htmlUrl=fact["htmlUrl"])), sort=True)


class RetrievalTopics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def read(name):
            return strict_json.loads((DIST / name).read_bytes())

        data = read("fact-map.json")
        cls.facts = index(data["records"], "answerId")
        cls.cells = data["intentCoverage"]["observedCells"]
        edition = read("graph.jsonld")
        cls.raw = index(edition["@graph"], "@id")
        _, cls.graph = pages.collect_nodes([edition], HOME)
        cls.prov = index(read("provenance.jsonld")["@graph"], "@id")
        with (DIST / "clinical-passages.jsonl").open(encoding="utf-8") as stream:
            # Multiple editorial fragments can share a heading. The dedicated
            # answer anchors alone form the one-to-one projection checked here.
            rows = (p for p in map(strict_json.loads, stream) if p["htmlId"].startswith("answer-"))
            cls.passages = index(rows, "htmlUrl")

    def test_recompute_answer_source_and_passage_hashes(self):
        for aid, fact in self.facts.items():
            with self.subTest(answer=aid):
                self.assertEqual(fact["sourceHashSha256"], source_hash(fact, self.raw))
                payload = {k: fact[k] for k in ("question", "answer", "language", "htmlUrl")}
                self.assertEqual(fact["passageHashSha256"], digest(payload))
                self.assertEqual(fact["answerHashSha256"], sha256(fact["answer"].encode()).hexdigest())

    def test_topics_and_location_affect_the_source_even_if_answer_text_is_unchanged(self):
        fact = next(f for f in self.facts.values() if f["serviceIds"])
        aid = fact["answerId"]
        node = self.raw[aid]
        wrong = {**node, "about": {"@id": "/not-the-subject"}}
        self.assertNotEqual(source_hash(fact, {**self.raw, aid: wrong}), fact["sourceHashSha256"])
        self.assertNotEqual(source_hash({**fact, "htmlUrl": HOME}, self.raw), fact["sourceHashSha256"])

    def check_topics(self, fact):
        nodes = [self.graph[fact[k]] for k in ("questionId", "answerId")]
        topics = refs(nodes[0], "about") | refs(nodes[1], "about")
        concepts = {k for k in topics if pages.types(self.graph[k]) & CONCEPT_TYPES}
        services = {k for k in concepts if "Service" in pages.types(self.graph[k])
                    and DOCTOR in refs(self.graph[k], "provider")}
        self.assertEqual(fact["aboutIds"], sorted(topics))
        self.assertEqual(fact["subjectIds"], sorted(topics))
        self.assertEqual(fact["clinicalConceptIds"], sorted(concepts))
        self.assertEqual(fact["serviceIds"], sorted(services))
        self.assertEqual(fact["authorityAttribution"]["explicitServiceIds"], sorted(services))
        self.assertEqual(fact["serviceRelationships"], [
            dict(conceptId=k, relationship="offered-service-topic", providerId=DOCTOR)
            if k in services else dict(conceptId=k, relationship="clinical-topic")
            for k in sorted(concepts)])
        related = {fact["answerId"], fact["questionId"], fact["sourceUrl"] + "#webpage",
                   *topics, *fact["evidenceIds"], *refs(nodes[0], "citation"), *refs(nodes[1], "citation")}
        self.assertEqual(fact["graphNodeIds"], sorted(related))
        self.assertEqual(fact["candidateGraphNodeIds"], sorted(related | set(fact["candidateEvidenceIds"])))
        for suffix in ("", "/retrieval-record"):
            node = self.prov[fact["passageId"] + suffix]
            self.assertEqual(refs(node, "about"), topics)
            self.assertEqual(refs(node, "mentions"), related)
            self.assertEqual(node["sourceHashSha256"], fact["sourceHashSha256"])
        row = self.passages[fact["sourceUrl"] + "#answer-" + fact["htmlId"]]
        self.assertIn(fact["answerId"], row["relatedAnswerIds"])
        self.assertEqual(row["clinicalConceptIds"], sorted(concepts))

    def test_canonical_topics_and_services_across_retrieval_exports(self):
        for aid, fact in self.facts.items():
            with self.subTest(answer=aid):
                self.check_topics(fact)

    def test_unverified_provider_and_missing_service_are_detected(self):
        fact = next(f for f in self.facts.values() if f["serviceIds"])
        broken = deepcopy(fact)
        broken["serviceIds"] = []
        with self.assertRaises(AssertionError):
            self.check_topics(broken)
        broken = deepcopy(fact)
        broken["serviceRelationships"][0]["providerId"] = HOME + "office"
        with self.assertRaises(AssertionError):
            self.check_topics(broken)

    def test_observed_intents_and_scoped_evidence(self):
        expected = defaultdict(list)
        for fact in self.facts.values():
            for subject in fact["subjectIds"]:
                for intent in fact["intentDimensions"]:
                    expected[subject, intent].append(fact)
        for row in self.cells:
            key = row["conceptId"], row["intentDimension"]
            self.assertIn(key, expected)
            facts = expected.pop(key)
            scoped = sorted(f["answerId"] for f in facts if f["evidenceBindings"])
            self.assertEqual(row["answerIds"], sorted(f["answerId"] for f in facts))
            self.assertEqual(row["scopedEvidenceAnswerIds"], scoped)
            self.assertEqual(row["status"], "scoped-evidence-present" if scoped else "answer-present")
        self.assertFalse(expected)

    def test_text_export_preserves_source_topics_and_authority(self):
        fields = {"About IDs": "aboutIds", "Graph Node IDs": "graphNodeIds",
                  "Source Hash SHA-256": "sourceHashSha256", "Authority attribution": "authorityAttribution",
                  "Canonical subject IDs": "subjectIds", "Clinical concept IDs": "clinicalConceptIds",
                  "Service IDs": "serviceIds", "Service relationships": "serviceRelationships",
                  "Assertion-specific evidence bindings": "evidenceBindings"}
        seen = set()
        for block in (DIST / "answers.txt").read_text(encoding="utf-8").strip().split("\n\n---\n\n"):
            lines = {}
            for line in block.split("\n"):
                label, raw = line.split(": ", 1)
                self.assertNotIn(label, lines)
                lines[label] = strict_json.loads(raw)
            aid = lines["Answer ID"]
            self.assertNotIn(aid, seen)
            seen.add(aid)
            for key, field in fields.items():
                self.assertEqual(lines[key], self.facts[aid][field], (aid, field))
        self.assertEqual(seen, self.facts.keys())
