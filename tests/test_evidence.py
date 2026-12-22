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

    def test_archive_preserves_original_and_retrieves_the_same_profile(self):
        key = ev.SITE + "evidence-tajrobe-wiki"
        original = self.sources[key]["url"]
        captured = "https://web.archive.org/web/20261020152921/" + original
        self.assertEqual(self.graph[key]["url"], captured)
        self.assertEqual(self.prov[key]["dcterms:identifier"], original)
        ev.check_sources(self.sources, self.graph, self.prov)
        for changes in ({"url": original}, {"url": captured + "-other"},
                        {"archivedAt": {"@id": captured.replace("20261020", "20261021")}},
                        {"dcterms:identifier": captured}, {"archivedAt": None},
                        {"mainEntity": {"@id": ev.SITE + "someone-else"}}):
            for pos in (0, 1):
                editions = [self.graph, self.prov]
                doc = editions[pos]
                editions[pos] = {**doc, key: {**doc[key], **changes}}
                with self.subTest(changes=changes, edition=pos), self.assertRaisesRegex(
                        ValueError, "Archived evidence mismatch"):
                    ev.check_sources(self.sources, *editions)
        wrong = {**self.sources, key: {**self.sources[key], "url": captured}}
        with self.assertRaisesRegex(ValueError, "Archived evidence mismatch"):
            ev.check_sources(wrong, self.graph, self.prov)
        with self.assertRaisesRegex(ValueError, "Missing archived evidence"):
            ev.check_sources({k: v for k, v in self.sources.items() if k != key}, self.graph, self.prov)

    def test_an_unreviewed_copy_cannot_replace_another_source(self):
        key = next(k for k, v in self.sources.items() if v["url"] and k not in ev.CAPTURES)
        url = "https://web.archive.org/web/20261020152921/" + self.sources[key]["url"]
        copy = {**self.graph[key], "url": url, "archivedAt": {"@id": url},
                "dcterms:identifier": self.sources[key]["url"]}
        with self.assertRaisesRegex(ValueError, "Evidence URL"):
            ev.check_sources(self.sources, {**self.graph, key: copy}, self.prov)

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

    def test_editorial_map_requires_exact_and_disjoint_coverage(self):
        mapping = read("editorial-answer-map.json")
        rows = mapping["records"]
        ev.check_editorial_map(mapping, rows[::-1])
        ev.check_editorial_map({**mapping, "records": []}, [])
        with self.assertRaisesRegex(ValueError, "scope"):
            ev.check_editorial_map({**mapping, "inheritsPageReview": True}, rows)
        for replacement in (rows[:-1], [*rows, rows[0]], [*rows, next(iter(self.facts.values()))]):
            with self.assertRaisesRegex(ValueError, "coverage|repeated"):
                ev.check_editorial_map({**mapping, "records": replacement}, rows)
        for key, value in (("textHashSha256", "0" * 64), ("passageId", "urn:swapped"),
                           ("htmlUrl", ev.SITE), ("questionId", "urn:wrong"),
                           ("annotationReviewStatus", "physician-reviewed"), ("reviewedBy", ev.DOCTOR),
                           ("answerAuthorId", ev.SITE + "office")):
            changed = [{**rows[0], key: value}, *rows[1:]]
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "mapping or review"):
                ev.check_editorial_map({**mapping, "records": changed}, rows)

    def test_editorial_excerpts_bind_exact_passage_without_page_approval(self):
        row = read("editorial-answer-map.json")["records"][0]
        passage = self.passages[row["passageId"]]
        url = passage["sourceUrl"]
        doc = ev.load_page(DIST / (url.removeprefix(ev.SITE) + ".html"))
        _, named = ev.collect_nodes(ev.active_documents(doc), url)
        aid, qid = row["answerId"], row["questionId"]

        def project(nodes=named, candidates=(passage,)):
            locations = {passage["htmlUrl"]: candidates}
            return list(ev.editorial_excerpts(nodes, url, self.facts, locations))

        self.assertEqual(project(), [row])
        for candidates in ((), (passage, passage)):
            with self.assertRaisesRegex(ValueError, "one exact"):
                project(candidates=candidates)
        for key, update, message in (
                (aid, {"text": named[aid]["text"] + " "}, "one exact"),
                (qid, {"acceptedAnswer": {"@id": next(iter(self.facts))}}, "attribution"),
                (aid, {"author": {"@id": ev.SITE + "office"}}, "attribution"),
                (aid, {"schema:reviewedBy": {"@id": ev.DOCTOR}}, "review claim"),
                (qid, {ev.SC + "lastReviewed": "2026-10-04"}, "review claim")):
            with self.subTest(update=update), self.assertRaisesRegex(ValueError, message):
                project({**named, key: {**named[key], **update}})
        for update in ({"annotationReviewStatus": "physician-reviewed"},
                       {"annotationReviewedBy": ev.DOCTOR}, {"relatedAnswerIds": [next(iter(self.facts))]}):
            with self.subTest(update=update), self.assertRaisesRegex(ValueError, "passage review"):
                project(candidates=({**passage, **update},))

    def test_source_credit_does_not_confer_review_or_speaker_credit(self):
        unreviewed = next(row for row in self.passages.values()
                          if not row["reviewedBy"] and "mediaCue" in row)
        ev.check_source_credit(unreviewed, self.graph)
        for key in ("sourceAuthorId", "sourcePublisherId"):
            sample = unreviewed.copy()
            sample.pop(key)
            for row in (sample, {**sample, key: ev.SITE + "office"}):
                with self.subTest(field=key), self.assertRaisesRegex(ValueError, "Wrong source"):
                    ev.check_source_credit(row, self.graph)
        with self.assertRaisesRegex(ValueError, "reviewer differs"):
            ev.check_source_credit({**unreviewed, "reviewedBy": [ev.DOCTOR]}, self.graph)
        for key in ("authorId", "speaker", "transcriptAuthorId"):
            with self.subTest(field=key), self.assertRaisesRegex(ValueError, "speech attribution"):
                ev.check_source_credit({**unreviewed, key: ev.DOCTOR}, self.graph)
        key = unreviewed["sourceUrl"] + "#webpage"
        with self.assertRaisesRegex(ValueError, "Missing passage source"):
            ev.check_source_credit({**unreviewed, "entityIds": [ev.DOCTOR]}, self.graph)
        other = {**self.graph[key], "author": {"@id": ev.SITE + "office"}}
        with self.assertRaisesRegex(ValueError, "Wrong source author"):
            ev.check_source_credit(unreviewed, {**self.graph, key: other})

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
