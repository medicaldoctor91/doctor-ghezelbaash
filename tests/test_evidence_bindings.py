"""Exercise local semantic and provenance checks on copies, without writing dist."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from tools import evidence as ev


DIST = Path(__file__).resolve().parents[1] / "dist"


def read(name):
    return json.loads((DIST / name).read_bytes())


class EvidenceBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = {name: read(name) for name in ("doi-policy.json", "release-provenance.json",
                     "datapackage.json", "croissant.json", "entity-facts.csv-metadata.json")}
        cls.graph = ev.index(read("graph.jsonld")["@graph"], "@id")
        cls.prov = ev.index(read("provenance.jsonld")["@graph"], "@id")
        cls.sources = ev.index(read("evidence-snapshot.json")["evidence"], "id")
        mapping = read("fact-map.json")
        cls.facts = ev.index(mapping["records"], "answerId")
        cls.review = mapping["physicianReview"]
        cls.release = mapping["release"]

    def test_pending_review_predicate_aliases(self):
        pending = ev.SITE + "article#answer"
        page = ev.SITE + "article"
        base = {"@context": "https://schema.org", "@id": pending, "@type": "Answer"}
        alias = {"@context": {"editor": {"@id": ev.SC + "reviewedBy", "@type": "@id"}},
                 "@id": page, "editor": ev.DOCTOR}
        ev.check_pending_claims([base, alias], page, {pending})
        for key in (pending, "#answer"):
            statement = {**alias, "@id": key}
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "Editorial review"):
                ev.check_pending_claims([base, statement], page, {pending})
        with self.assertRaisesRegex(ValueError, "Editorial review"):
            ev.check_pending_claims([{"@id": page, "@graph": [statement]}], page, {pending})

    def test_unresolved_context_is_never_downloaded(self):
        other = "https://example.invalid/context"
        for context in ([ev.SC, other], {"@import": other}, {"term": {"@context": other}}):
            with self.subTest(context=context), patch("urllib.request.urlopen",
                    side_effect=AssertionError("Network call")), self.assertRaisesRegex(ValueError, "context"):
                ev.check_pending_claims([{"@context": context}], ev.SITE, {"urn:pending"})

    def test_review_dates_match_the_receipt(self):
        key = next(k for k, f in self.facts.items() if f["evidenceBindings"])
        changed = deepcopy(self.facts[key])
        changed["evidenceBindings"][0]["reviewedAt"] = "1900-01-01"
        with self.assertRaisesRegex(ValueError, "Wrong evidence reviewer"):
            ev.check_review(self.review, {**self.facts, key: changed}, self.prov)
        key = next(k for k, row in self.prov.items() if ev.ONT + "reviewAttestation" in row)
        stamp = {ev.SC + "lastReviewed": {"@value": "1900-01-01"}}
        with self.assertRaisesRegex(ValueError, "review annotation"):
            ev.check_review(self.review, self.facts, {**self.prov, key: {**self.prov[key], **stamp}})

    def test_archive_source_must_match_across_graphs(self):
        current = self.files["doi-policy.json"]["currentArchive"]
        key = current["url"]
        wrong = "https://example.invalid/other/tree/" + current["sourceCommit"]
        row = {**self.prov[key], "prov:wasDerivedFrom": {"@id": wrong}}
        with self.assertRaisesRegex(ValueError, "archive identity"):
            ev.check_dataset(self.files, self.graph, {**self.prov, key: row})

    def test_incomplete_assessment(self):
        key = next(s["assessmentIds"][0] for s in self.sources.values() if s["assessmentIds"])
        for members in ([], self.prov[key]["prov:hadMember"][1:]):
            changed = {**self.prov[key], "prov:hadMember": members}
            with self.assertRaisesRegex(ValueError, "Assessment mismatch"):
                ev.check_sources(self.sources, self.graph, {**self.prov, key: changed})

    def test_missing_source_on_passage(self):
        with (DIST / "clinical-passages.jsonl").open(encoding="utf8") as f:
            passages = ev.index(map(json.loads, f), "passageId")
        row = next(p for p in passages.values() if p["matchedEvidenceBindings"])
        del row["matchedEvidenceBindings"][0]["sourceId"]
        with self.assertRaisesRegex(ValueError, "Misattributed passage"):
            ev.check_passages(passages, self.facts, self.graph, ev.html_text(DIST), self.release)
