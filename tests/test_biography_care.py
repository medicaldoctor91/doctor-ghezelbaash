"""Protect the clinical, research and teaching paths of the biography."""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
import unittest
from urllib.parse import urljoin

from tests import physician_directory as directory
from tests.test_clinical_connections import BIO, BIO_PAGE, OFFICE
from tests.test_delivered_physician import extract, check_practice_and_care
from tools import claim_edges, page_revisions, pages, strict_json
from tools.relationships import DOCTOR, HOME, refs

DIST = Path(__file__).resolve().parents[1] / "dist"
CHANNEL = directory.CHANNEL
KG = HOME + "ontology/"
DC = "http://purl.org/dc/terms/"
INJECTION = HOME + "procedure-botulinum-toxin-aesthetic-treatment"
LIFT = HOME + "procedure-thread-lift"
WORKSHOP = HOME + "advanced-thread-lift-workshop-tehran-1401-11"
VIDEO = HOME + "video-thread-lift-workshop"
WATCH = HOME + "video-saeed-ghezelbash-thread-lift-workshop#webpage"
INTERVIEW = HOME + "evidence-iranmedlabs-interview"
TOXIN = HOME + "biomedical-concept-botulinum-toxin-a"
SPECIALTY = HOME + "medical-specialty-aesthetic-medicine"
PAPERS = {
    HOME + "article-omega-3-bipolar-i-2016",
    HOME + "article-mdd-attachment-dissociation-trauma-2021",
}
PRESENTATION = HOME + "presentation-attachment-style-dissociative-depression-2017"
PREPRINT = HOME + "wikiversity-individualized-botulinum-toxin-focused-review"
EDUCATION = {
    HOME + "wikiversity-botulinum-toxin-aesthetic-medicine",
    HOME + "wikiversity-facial-assessment-before-aesthetic-botulinum-toxin",
}
PLACEMENT = HOME + "skill-thread-lifting"
PLANNING = HOME + "skill-botulinum-toxin-treatment-planning"
ASSESSMENT = HOME + "skill-clinical-facial-aesthetic-assessment"


def projection(doc):
    """Only an expanded IRI can establish a relationship."""
    arcs = defaultdict(set)
    labels = defaultdict(set)
    for subject, predicate, kind, value, lexical in claim_edges.statements(doc, BIO):
        prop = claim_edges.schema_key(predicate) or predicate
        if kind == "IRI":
            arcs[subject, prop].add(value)
        elif kind == "literal":
            labels[subject, prop].add(lexical)
    return arcs, labels


def clinical_links(doc, services):
    """Match the physician's visible practice note to the independent directory."""
    block = page_revisions.visible(doc, '//main/article//*[@id="clinical-decisions"]')
    note = page_revisions.visible(block, './p[contains(., "معاینه و درمان را خودم انجام می‌دهم")]')
    pages.require("کرمانشاه" in note.text_content(), "Missing practice location")
    targets = []
    for a in block.xpath('.//a'):
        pages.require(not a.xpath(page_revisions.HIDDEN) and a.text_content().strip(),
                      "Hidden or unlabelled clinical link")
        targets.append(urljoin(BIO, a.get("href", "")))
    expected = [pages.ORIGIN + directory.ROSTER[item]["url"] for item in services]
    pages.require(Counter(targets) == Counter(expected), "Clinical guide mismatch")


def placements(arcs, labels):
    """Neither the office nor a cited work is the practitioner or the page subject."""
    for subject, prop, expected in (
        (BIO_PAGE, "mainEntity", DOCTOR),
        (OFFICE + "#webpage", "mainEntity", OFFICE),
        (INTERVIEW, "mainEntity", DOCTOR),
        (WORKSHOP, "location", HOME + "city-tehran"),
        (WORKSHOP, "instructor", DOCTOR),
        (VIDEO, "creator", DOCTOR),
        (VIDEO, "recordedAt", WORKSHOP),
        (WATCH, "mainEntity", VIDEO),
        (VIDEO, "mainEntityOfPage", WATCH),
    ):
        pages.require(arcs[subject, prop] == {expected}, f"Incorrect {prop} for {subject}")
    pages.require(arcs[INTERVIEW, "author"] and
                  not arcs[INTERVIEW, "author"] & {DOCTOR, OFFICE}, "Interview editorial credit")
    pages.require(labels[PREPRINT, "creativeWorkStatus"] == {"Preprint under public peer review"},
                  "Preprint status")
    for work in EDUCATION | {PREPRINT}:
        pages.require(arcs[work, "author"] == {DOCTOR}
                      and {TOXIN, SPECIALTY} <= arcs[work, "about"]
                      and work in arcs[SPECIALTY, "subjectOf"], "Missing author or subject")
    for skill, evidence in ((PLANNING, PREPRINT), (ASSESSMENT, PREPRINT),
                            (PLACEMENT, WORKSHOP), (PLACEMENT, VIDEO)):
        pages.require(skill in arcs[DOCTOR, "skills"] and skill in arcs[DOCTOR, "knowsAbout"]
                      and skill in arcs[evidence, KG + "supports"]
                      and evidence in arcs[skill, KG + "supportedBy"], "Unsupported skill")


class BiographyCare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = pages.load_page(DIST / (BIO.removeprefix(HOME) + ".html"))
        cls.local = pages.collect_nodes(pages.active_documents(cls.doc), BIO)[1]
        graph = strict_json.loads((DIST / "graph.jsonld").read_bytes())
        cls.edition = pages.collect_nodes([graph], HOME)[1]
        cls.ld, cls.md = extract(cls.doc, BIO)
        cls.arcs, cls.labels = projection(cls.doc)
        cls.services = directory.legacy(BIO)

    def test_visible_clinical_links_and_credit(self):
        clinical_links(self.doc, self.services)
        for selector, key, value in (
            ("./p[last()]", "hidden", ""),
            (".//a", "aria-hidden", "true"),
            (".//a", "href", OFFICE),
            ('.//a[contains(@href, "#")]', "href", "/acne-pigmentation-and-scars"),
        ):
            copy = deepcopy(self.doc)
            block = copy.get_element_by_id("clinical-decisions")
            block.xpath(selector)[0].set(key, value)
            with self.subTest(target=selector, attribute=key), self.assertRaises(ValueError):
                clinical_links(copy, self.services)

    def test_clinical_roles_use_the_existing_directory(self):
        self.assertTrue({INJECTION, LIFT} <= self.services <= directory.services(OFFICE))
        self.assertEqual(self.ld[DOCTOR, "availableService"], self.services)
        self.assertEqual(self.ld[CHANNEL, "providesService"], self.services)
        self.assertCountEqual(self.md[CHANNEL, "providesService"], self.services)
        check_practice_and_care(self.ld, self.md, self.local, self.edition, BIO)
        for item in self.services:
            with self.subTest(service=item):
                self.assertIn("Service", pages.types(self.local[item]))
                self.assertTrue(pages.types(self.local[item]) & {"MedicalTherapy", "MedicalProcedure"})
                self.assertLessEqual(pages.types(self.local[item]), pages.types(self.edition[item]))
                self.assertEqual(refs(self.local[item], "url"), refs(self.edition[item], "url"))
                for key, target in (("provider", DOCTOR), ("availableChannel", CHANNEL)):
                    self.assertEqual(self.arcs[item, key], {target})
                    self.assertEqual(self.md[item, key], [target])
                    self.assertEqual(refs(self.edition[item], key), {target})
                skills = self.arcs[item, DC + "subject"] & self.arcs[DOCTOR, "skills"]
                self.assertTrue(skills)
                for skill in skills:
                    self.assertIn(skill, self.arcs[item, DC + "relation"])
                    self.assertIn(item, self.arcs[skill, DC + "relation"])
        for subject, key in ((OFFICE, "availableService"), (OFFICE, "makesOffer"),
                             (DOCTOR, "makesOffer")):
            self.assertFalse(self.ld[subject, key] or self.md[subject, key])

    def test_scientific_authorship_preserves_roles_and_existing_labels(self):
        placements(self.arcs, self.labels)
        authored = PAPERS | EDUCATION | {PREPRINT, PRESENTATION}
        self.assertTrue(authored <= self.arcs[DOCTOR, KG + "authoredWork"])
        self.assertTrue(PAPERS | {PREPRINT} <= self.arcs[DOCTOR, KG + "researchOutput"])
        self.assertTrue(authored <= self.arcs[BIO_PAGE, "citation"])
        self.assertNotIn(INTERVIEW, self.arcs[DOCTOR, KG + "authoredWork"])
        for work in authored:
            self.assertIn(DOCTOR, self.arcs[work, "author"])
            self.assertNotIn(OFFICE, self.arcs[work, "author"])
        for paper in PAPERS:
            self.assertEqual(self.local[paper]["author"], self.edition[paper]["author"])
            self.assertEqual(self.local[paper]["creditText"], self.edition[paper]["creditText"])
        for k in ("subjectOf", "skills", "workLocation", "knowsAbout"):
            self.assertEqual(Counter(self.md[DOCTOR, k]), Counter(self.arcs[DOCTOR, k]))
        self.assertTrue({OFFICE, HOME + "city-kermanshah"} <= self.arcs[DOCTOR, "workLocation"])
        self.assertTrue({OFFICE + "#webpage", WATCH, BIO_PAGE} <= self.arcs[DOCTOR, "subjectOf"])
        for item in (HOME + "credential-doctor-of-medicine", HOME + "irimc-credential-167430"):
            self.assertIn(item, self.arcs[DOCTOR, "hasCredential"])
            self.assertIn(item, self.arcs[DOCTOR, "subjectOf"])
            self.assertIn(DOCTOR, self.arcs[item, "about"])
        for service in self.services - {LIFT, INJECTION}:
            for work in EDUCATION | {PREPRINT, VIDEO, WORKSHOP}:
                self.assertNotIn(service, self.arcs[work, "about"])

    def test_office_credit_and_wrong_venue_fail_in_either_format(self):
        for item in sorted(self.services):
            for subject, field, wrong in (
                (item, "provider", OFFICE),
                (item, "availableChannel", HOME + "wrong-channel"),
                (CHANNEL, "serviceLocation", HOME + "city-tehran"),
                (CHANNEL, "providesService", OFFICE),
            ):
                for fmt in ("ld", "md"):
                    with self.subTest(item=item, field=field, fmt=fmt), self.assertRaises(ValueError):
                        graph, inline = deepcopy(self.ld), deepcopy(self.md)
                        if fmt == "ld":
                            graph[subject, field] = {wrong}
                        else:
                            inline[subject, field] = [wrong]
                        check_practice_and_care(graph, inline, self.local, self.edition, BIO)

    def test_scientific_misattribution_and_unfounded_status_fail(self):
        for subject, prop, obj in (
            (WORKSHOP, "location", OFFICE), (WORKSHOP, "instructor", OFFICE),
            (BIO_PAGE, "mainEntity", OFFICE), (INTERVIEW, "author", DOCTOR),
            (PREPRINT, "author", OFFICE), (PREPRINT, "about", LIFT),
            (PLANNING, KG + "supportedBy", VIDEO), (PLACEMENT, KG + "supportedBy", PREPRINT),
        ):
            mutated = deepcopy(self.arcs)
            mutated[subject, prop] = {obj}
            with self.subTest(subject=subject, prop=prop), self.assertRaises(ValueError):
                placements(mutated, self.labels)
        labels = deepcopy(self.labels)
        labels[PREPRINT, "creativeWorkStatus"] = {"Published after peer review"}
        with self.assertRaisesRegex(ValueError, "Preprint status"):
            placements(self.arcs, labels)
