"""Mutations of live file relationships in memory only."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from tools import evidence as ev

DIST = Path(__file__).resolve().parents[1] / "dist"


def read(name):
    return json.loads((DIST / name).read_text(encoding="utf-8"))


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = {name: read(name) for name in ("doi-policy.json", "release-provenance.json",
                     "datapackage.json", "croissant.json", "entity-facts.csv-metadata.json")}
        cls.graph = ev.index(read("graph.jsonld")["@graph"], "@id")
        cls.prov = ev.index(read("provenance.jsonld")["@graph"], "@id")
        cls.facts = ev.index(read("fact-map.json")["records"], "answerId")
        cls.release = read("fact-map.json")["release"]
        cls.sources = ev.index(read("evidence-snapshot.json")["evidence"], "id")
        cls.pages = ev.html_text(DIST)
        with (DIST / "clinical-passages.jsonl").open(encoding="utf-8") as stream:
            cls.passages = ev.index(map(json.loads, stream), "passageId")

    def test_current_dist(self):
        ev.validate_dist(DIST)

    def test_archive_revision_cannot_follow_site_revision(self):
        policy = deepcopy(self.files["doi-policy.json"])
        policy["currentArchive"]["sourceCommitReference"] = "release-provenance.json#/sourceCommit"
        with self.assertRaisesRegex(ValueError, "Unbound archive"):
            ev.check_policy(policy)

    def test_snapshot_cannot_download_collection_or_escape_record(self):
        for suffix in ("", "%2e%2e%2fother.zip"):
            policy = deepcopy(self.files["doi-policy.json"])
            binding = policy["downloadBindings"]
            binding["bundle"] = binding["publicPrefix"] + suffix if suffix else policy["concept"]["url"]
            with self.assertRaisesRegex(ValueError, "download"):
                ev.check_policy(policy)

    def test_misassigned_archive_source(self):
        key = self.files["doi-policy.json"]["currentArchive"]["url"]
        graph = {**self.graph, key: {**self.graph[key], "prov:wasDerivedFrom": {"@id": "urn:other"}}}
        with self.assertRaisesRegex(ValueError, "archive identity"):
            ev.check_dataset(self.files, graph, self.prov)

    def test_stale_embedded_policy(self):
        files = deepcopy(self.files)
        files["datapackage.json"]["x-doi-policy"]["currentArchive"]["sourceCommitReference"] = "wrong"
        with self.assertRaisesRegex(ValueError, "policy copies"):
            ev.check_dataset(files, self.graph, self.prov)

    def test_substitute_author_or_dataset(self):
        for key in ("creator", "@id"):
            files = deepcopy(self.files)
            files["croissant.json"][key] = {"@id": "urn:other"} if key == "creator" else "urn:other"
            with self.assertRaisesRegex(ValueError, "dataset"):
                ev.check_dataset(files, self.graph, self.prov)

    def test_swapped_assessment(self):
        key = next(v["assessmentIds"][0] for v in self.sources.values() if v["assessmentIds"])
        prov = {**self.prov, key: {**self.prov[key], "isBasedOn": "urn:other"}}
        with self.assertRaisesRegex(ValueError, "Assessment mismatch"):
            ev.check_sources(self.sources, self.graph, prov)

    def test_orphan_assessment(self):
        key = next(k for k, v in self.sources.items() if v["assessmentIds"])
        sources = {**self.sources, key: {**self.sources[key], "assessmentIds": [], "assessments": []}}
        with self.assertRaisesRegex(ValueError, "Orphaned"):
            ev.check_sources(sources, self.graph, self.prov)

    def test_unsupported_span_and_broken_source(self):
        key = next(k for k, f in self.facts.items() if f["evidenceBindings"])
        for field in ("supportedText", "sourceId"):
            fact = deepcopy(self.facts[key])
            fact["evidenceBindings"][0][field] = "urn:missing"
            fact["scopedEvidenceIds"] = [b["sourceId"] for b in fact["evidenceBindings"]]
            with self.assertRaisesRegex(ValueError, "Invalid source"):
                ev.check_facts({**self.facts, key: fact}, self.graph, self.prov,
                               self.sources, self.pages, self.release)

    def test_missing_html_anchor_or_text(self):
        row = next(iter(self.passages.values()))
        for mapping in ({}, {row["htmlId"]: ""}):
            with self.assertRaisesRegex(ValueError, "Missing anchor"):
                ev.check_anchor(row, {row["sourceUrl"]: mapping}, row["text"])

    def test_review_requires_real_receipt_link(self):
        receipt = read("fact-map.json")["physicianReview"]
        receipt["approvedConfig"]["sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "review receipt"):
            ev.check_review(receipt, self.facts, self.prov)

    def test_edited_answer_cannot_inherit_approval(self):
        receipt = read("fact-map.json")["physicianReview"]
        key = next(k for k, f in self.facts.items() if f.get("annotationApprovalStatus") == "physician-approved")
        facts = {**self.facts, key: {**self.facts[key], "answerHashSha256": "0" * 64}}
        with self.assertRaisesRegex(ValueError, "review annotation"):
            ev.check_review(receipt, facts, self.prov)

    def test_edited_support_note_cannot_inherit_approval(self):
        receipt = read("fact-map.json")["physicianReview"]
        key = next(k for k, f in self.facts.items() if f["evidenceBindings"])
        changed = deepcopy(self.facts[key])
        changed["evidenceBindings"][0]["supportNote"] += " changed"
        with self.assertRaisesRegex(ValueError, "Approval scope"):
            ev.check_review(receipt, {**self.facts, key: changed}, self.prov)

    def test_pending_addition_does_not_expand_prior_approval(self):
        receipt = read("fact-map.json")["physicianReview"]
        extra = {"annotationApprovalStatus": "pending-physician-review"}
        ev.check_review(receipt, {**self.facts, "urn:additional": extra}, self.prov)

    def test_stale_passage_and_heading_hashes(self):
        key = next(iter(self.passages))
        for update in ({"textHashSha256": "0" * 64}, {"headingPath": ["Another heading"]}):
            changed = {**self.passages[key], **update}
            with self.assertRaisesRegex(ValueError, "Passage hash"):
                ev.check_passages({key: changed}, self.facts, self.graph, self.pages, self.release)

    def test_passage_identifier_is_not_a_frozen_hash(self):
        key, row = next((k, v) for k, v in self.passages.items() if not v["relatedAnswerIds"])
        changed = {"urn:another": {**row, "passageId": "urn:another"}}
        ev.check_passages(changed, {}, self.graph, self.pages, self.release)

    def test_broken_reciprocal_reference(self):
        key, row = next((k, v) for k, v in self.passages.items() if v["relatedAnswerIds"])
        with self.assertRaisesRegex(ValueError, "reciprocal"):
            ev.check_passages({key: row}, {a: {**self.facts[a], "relatedPassageIds": []}
                                          for a in row["relatedAnswerIds"]},
                              self.graph, self.pages, self.release)
