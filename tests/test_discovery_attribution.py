"""Follow physician attributions from discovery documents to their exact sources."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import unittest
from urllib.parse import urldefrag
from xml.etree import ElementTree as ET

from tools import pages, strict_json
from tools.relationships import DOCTOR, HOME, refs

DIST = Path(__file__).resolve().parents[1] / "dist"
BIO = HOME + "saeed-ghezelbash-research-education-and-clinical-decisions#webpage"
OFFICE = HOME + "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah"
SC = "https://schema.org/"
KG = HOME + "ontology/"


def single(node, prop):
    value, = refs(node, prop)
    return value


def label(value):
    if isinstance(value, list):
        value = next(x for x in value if x.get("@language") == "en")
    return pages.literal(value)


def targets(context, prop):
    values = [item["href"] for item in context.get(prop, [])]
    pages.require(len(values) == len(set(values)), f"Repeated link {prop}")
    return set(values)


def check_crosswalk(contexts, edition):
    def require_links(entity, key, ns=SC):
        expected = refs(edition[entity], key)
        pages.require(targets(contexts[entity], ns + key) == expected, f"Different {key} for {entity}")
        return expected

    for prop in ("skills", "knowsAbout", "workLocation", "performerIn"):
        require_links(DOCTOR, prop)
    for prop in ("hasCredential", "hasCertification"):
        for entity in require_links(DOCTOR, prop):
            pages.require(require_links(entity, "about") == {DOCTOR}, "Qualification detached from doctor")
            for agency in ("recognizedBy", "issuedBy"):
                require_links(entity, agency)
    for key, inverse in (("holdsProfessionalRole", "roleHolder"),
                         ("hasProfessionalRecognition", "recognitionRecipient")):
        for entity in require_links(DOCTOR, key, KG):
            pages.require(require_links(entity, inverse, KG) == {DOCTOR}, "Wrong professional attribution")
    for principal in (DOCTOR, OFFICE):
        for evidence in require_links(principal, "evidencedBy", KG):
            pages.require(principal in require_links(evidence, "evidencesEntity", KG), "Wrong evidence subject")
    for key in ("authoredWork", "researchOutput", "holdsProfessionalRole", "hasProfessionalRecognition"):
        pages.require(not targets(contexts[OFFICE], KG + key), "Transferred professional credit to office")
    authored = require_links(DOCTOR, "authoredWork", KG)
    pages.require(require_links(DOCTOR, "researchOutput", KG) <= authored, "Uncredited research")
    for key in authored:
        # Web links can only represent contributors with URIs. knowledge.xml
        # carries the complete ordered byline including people without URIs.
        people = pages.as_list(edition[key]["author"])
        ids = [v["@id"] for v in people if "@id" in v]
        pages.require(DOCTOR in ids and
                      [a["href"] for a in contexts[key]["author"]] == ids, "Wrong linked author order")
        if len(people) > 1:
            pages.require({HOME + "knowledge.xml", HOME + "graph.jsonld"} <=
                          targets(contexts[key], "describedby"), "Missing full byline")
    for key, entity in edition.items():
        if "Service" in pages.types(entity) and refs(entity, "provider") == {DOCTOR}:
            require_links(key, "subjectOf")
            for channel in require_links(key, "availableChannel"):
                pages.require(key in require_links(channel, "providesService"), "Wrong access channel")


def check_page(data, url, local, source):
    key = HOME + "webpage" if url == HOME else url + "#webpage"
    pages.require(targets(data[url], "author") == {DOCTOR}, "Missing representation author")
    for prop in ("url", "author", "publisher", "reviewedBy", "mainEntity"):
        relation = "author" if prop == "author" else SC + prop
        pages.require(targets(data[key], relation) == refs(local[key], prop) == refs(source[key], prop),
                      f"Incorrect WebPage {prop}")
    if url + "#article" in local:
        key = url + "#article"
        for prop in ("author", "publisher"):
            rel = "author" if prop == "author" else SC + prop
            pages.require(targets(data[key], rel) == refs(local[key], prop) == refs(source[key], prop)
                          == {DOCTOR}, f"Wrong article {prop}")


def check_service(node, source, contexts):
    service = node.attrib["id"]
    offer, = node.findall("offers")
    oid = offer.attrib["id"]
    pages.require(oid == single(source[service], "offers")
                  and service == single(source[oid], "itemOffered"), "Different offered service")
    pages.require(node.attrib["provider"] == offer.attrib["offeredBy"]
                  == single(source[service], "provider") == single(source[oid], "offeredBy")
                  == DOCTOR, "Wrong clinical provider")
    channel = single(source[service], "availableChannel")
    pages.require(service in refs(source[channel], "providesService"), "Wrong service channel")
    for key, prop, target in ((service, "provider", DOCTOR), (service, "offers", oid),
                              (oid, "offeredBy", DOCTOR), (oid, "itemOffered", service),
                              (service, "availableChannel", channel)):
        pages.require(targets(contexts[key], SC + prop) == {target}, f"Wrong {prop} in linkset")
    for prop in ("serviceLocation", "serviceUrl"):
        pages.require(targets(contexts[channel], SC + prop) == refs(source[channel], prop),
                      "Channel changed")


def check_work(element, source):
    work = source[element.attrib["id"]]
    authors = pages.as_list(work["author"])
    expected = [(x.get("@id"), label((source[x["@id"]] if "@id" in x else x)["name"]))
                for x in authors]
    actual = [(x.get("id"), x.text) for x in element.findall("author")]
    pages.require(expected == actual and sum(uid == DOCTOR for uid, _ in expected) == 1,
                  "Changed author list or order")
    pages.require(element.findtext("name") == label(work["name"]), "Work label changed")
    for prop in ("url", "datePublished", "dateCreated", "creativeWorkStatus", "temporalCoverage"):
        pages.require(element.get(prop) == (label(work[prop]) if prop in work else None),
                      f"Different {prop}")
    identifiers = {tuple(label(source[key][prop]) for prop in ("propertyID", "value", "url"))
                   for key in refs(work, "identifier")}
    pages.require(identifiers == {(v.get("propertyID"), v.get("value"), v.get("url"))
                                  for v in element.findall("identifier")}, "Work identifier mismatch")


class DiscoveryAttribution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        def read(name):
            return strict_json.loads((DIST / name).read_bytes())
        cls.edition = pages.collect_nodes([read("graph.jsonld")], HOME)[1]
        cls.xml = ET.parse(DIST / "knowledge.xml").getroot()
        contexts = read("linkset.json")["linkset"]
        cls.ctx = {v["anchor"]: v for v in contexts}
        pages.require(len(cls.ctx) == len(contexts), "Competing linkset anchors")
        cls.pending = {v["answerId"]: v["htmlUrl"]
                       for v in read("editorial-answer-map.json")["records"]}
        cls.reviewed = {v["answerId"] for v in read("fact-map.json")["records"]}

    def test_pages_articles_and_answer_fragments(self):
        found = Counter()
        for url in sorted(pages.sitemap(DIST)):
            html = pages.load_page(DIST / ((url.removeprefix(HOME) or "index") + ".html"))
            local = pages.collect_nodes(pages.active_documents(html), url)[1]
            with self.subTest(url=url):
                self.assertEqual(html.xpath('//head/link[@rel="linkset"]/@href'), ["/linkset.json"])
                check_page(self.ctx, url, local, self.edition)
                for key, node in local.items():
                    if "Answer" not in pages.types(node) or not key.startswith(url + "#"):
                        continue
                    found[key] += 1
                    anchor = self.pending.get(key, key)
                    page, frag = urldefrag(anchor)
                    self.assertEqual(page, url)
                    self.assertEqual(len(html.xpath('//*[@id=$id]', id=frag)), 1)
                    self.assertEqual(targets(self.ctx[anchor], "author"), {DOCTOR})
                    self.assertEqual(refs(node, "author"), {DOCTOR})
                    self.assertFalse(targets(self.ctx[anchor], SC + "reviewedBy"))
                    if key in self.pending:
                        self.assertNotIn(key, self.edition)
        self.assertEqual(found, Counter(self.reviewed | self.pending.keys()))

    def test_cannot_infer_review_from_authorship_or_assign_claims_to_the_office(self):
        url = BIO.split("#")[0]
        self.assertFalse(refs(self.edition[BIO], "reviewedBy"))
        for prop, target in (("author", OFFICE), (SC + "reviewedBy", DOCTOR)):
            altered = {**self.ctx, BIO: {**self.ctx[BIO], prop: [{"href": target}]}}
            with self.subTest(prop=prop), self.assertRaisesRegex(ValueError, "Incorrect WebPage"):
                check_page(altered, url, self.edition, self.edition)


    def test_links_preserve_the_two_principals_and_their_contexts(self):
        doctor, office = self.ctx[DOCTOR], self.ctx[OFFICE]
        self.assertEqual(targets(doctor, SC + "practicesAt"), {OFFICE})
        self.assertEqual(targets(doctor, SC + "owns"), refs(self.edition[DOCTOR], "owns"))
        for key in ("owner", "founder"):
            self.assertEqual(targets(office, SC + key), {DOCTOR})
        self.assertEqual(targets(office, SC + "mainEntityOfPage"), {OFFICE + "#webpage"})
        self.assertEqual(targets(doctor, SC + "mainEntityOfPage"), {HOME + "webpage"})
        self.assertIn(BIO, targets(doctor, SC + "subjectOf"))
        self.assertEqual(self.xml.find("physician").get("subjectOf"), BIO)
        self.assertEqual(self.xml.find("clinic").get("founder"), DOCTOR)
        for key in ("hasCredential", "hasCertification", "hasOfferCatalog", "availableService", "makesOffer"):
            self.assertEqual(targets(doctor, SC + key), refs(self.edition[DOCTOR], key))
            self.assertFalse(targets(office, SC + key))
        for key in ("skills", "hasOccupation"):
            values = targets(doctor, SC + key)
            self.assertTrue(values and values <= refs(self.edition[DOCTOR], key))
            self.assertFalse(targets(office, SC + key))

    def test_services_and_questions(self):
        services = self.xml.findall("services/service")
        expected = {key for key, item in self.edition.items()
                    if "Service" in pages.types(item) and refs(item, "provider") == {DOCTOR}}
        self.assertCountEqual([x.get("id") for x in services], expected)
        for node in services:
            with self.subTest(service=node.get("id")):
                check_service(node, self.edition, self.ctx)
        for role, other in (("offeredBy", OFFICE), ("id", services[1].find("offers").get("id"))):
            altered = deepcopy(services[0])
            altered.find("offers").set(role, other)
            with self.subTest(role=role), self.assertRaisesRegex(ValueError, "provider|offered service"):
                check_service(altered, self.edition, self.ctx)
        answers = []
        for question in self.xml.findall("questions/question"):
            key = question.get("id")
            answer, = question.findall("acceptedAnswer")
            aid = answer.get("id")
            self.assertEqual(aid, single(self.edition[key], "acceptedAnswer"))
            self.assertEqual(answer.attrib, {"id": aid, "author": DOCTOR})
            self.assertEqual(refs(self.edition[aid], "author"), {DOCTOR})
            self.assertEqual(question.text, label(self.edition[key]["name"]))
            answers.append(aid)
        self.assertCountEqual(answers, self.reviewed)

    def test_edition_links_keep_both_ends_and_document_unlinked_authors(self):
        check_crosswalk(self.ctx, self.edition)
        paper = next(k for k in refs(self.edition[DOCTOR], "researchOutput")
                     if len(self.ctx[k]["author"]) > 1)
        service = next(x.get("id") for x in self.xml.findall("services/service")
                       if refs(self.edition[x.get("id")], "subjectOf"))
        for subject, field in ((paper, "author"), (paper, "describedby"),
                               (DOCTOR, KG + "authoredWork"), (DOCTOR, SC + "skills"),
                               (service, SC + "subjectOf"), (OFFICE, KG + "evidencedBy")):
            broken = deepcopy(self.ctx)
            broken[subject][field].pop()
            with self.subTest(subject=subject, field=field), self.assertRaises(ValueError):
                check_crosswalk(broken, self.edition)
        broken = deepcopy(self.ctx)
        broken[OFFICE][KG + "researchOutput"] = broken[DOCTOR][KG + "researchOutput"]
        with self.assertRaisesRegex(ValueError, "Transferred professional credit"):
            check_crosswalk(broken, self.edition)

    def test_authored_works_keep_their_real_bylines(self):
        file = DIST / (BIO.removeprefix(HOME).split("#")[0] + ".html")
        page = pages.collect_nodes(pages.active_documents(pages.load_page(file)), HOME)[1]
        authored = refs(self.edition[DOCTOR], "authoredWork")
        expected = {k for k in refs(page[BIO], "citation") & authored
                    if any(v.get("@id") == DOCTOR for v in pages.as_list(self.edition[k].get("author", [])))}
        works = self.xml.findall("works/work")
        self.assertCountEqual([x.get("id") for x in works], expected)
        for el in works:
            with self.subTest(work=el.get("id")):
                check_work(el, self.edition)
        bad = deepcopy(next(e for e in works if len(e.findall("author")) > 1))
        bad.remove(next(a for a in bad.findall("author") if a.get("id") != DOCTOR))
        with self.assertRaisesRegex(ValueError, "Changed author list"):
            check_work(bad, self.edition)

    def test_teacher_and_training_provider_are_distinct(self):
        course, = self.xml.findall("course")
        session, = course.findall("courseInstance")
        cid, sid = course.get("id"), session.get("id")
        self.assertEqual(course.get("provider"), OFFICE)
        self.assertEqual(targets(self.ctx[cid], SC + "provider"), {OFFICE})
        self.assertEqual(targets(self.ctx[cid], SC + "hasCourseInstance"), {sid})
        self.assertEqual(refs(self.edition[cid], "hasCourseInstance"), {sid})
        self.assertEqual(refs(self.edition[cid], "provider"), {OFFICE})
        self.assertEqual(session.get("startDate"), pages.literal(self.edition[sid]["startDate"]))
        self.assertEqual(session.get("location"), single(self.edition[sid], "location"))
        for role in ("instructor", "performer"):
            self.assertEqual(session.get(role), DOCTOR)
            self.assertEqual(refs(self.edition[sid], role), {DOCTOR})
            self.assertEqual(targets(self.ctx[sid], SC + role), {DOCTOR})
        video, = [x for x in self.xml.findall("videos/video") if x.get("recordedAt") == sid]
        vid = video.get("id")
        self.assertEqual(vid, session.get("recordedIn"))
        self.assertEqual(targets(self.ctx[vid], SC + "recordedAt"), {sid})
        self.assertEqual(targets(self.ctx[sid], SC + "recordedIn"), {vid})
        self.assertIn(sid, targets(self.ctx[DOCTOR], SC + "performerIn"))
        for el in self.xml.findall("videos/video"):
            for role in ("creator", "copyrightHolder", "publisher", "url"):
                self.assertEqual(targets(self.ctx[el.get("id")], SC + role), {el.get(role)})
