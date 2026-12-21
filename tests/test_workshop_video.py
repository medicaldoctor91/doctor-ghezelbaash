"""The filming date is the class date. The clip has its own publication time."""
from datetime import date, datetime
from pathlib import Path
import unittest
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

from tools import answer_layout, claim_edges, microdata, pages, strict_json

ROOT = Path(__file__).resolve().parents[1] / "dist"
SITE = pages.ORIGIN + "/"
WATCH = "video-saeed-ghezelbash-thread-lift-workshop"
BIOGRAPHY = "saeed-ghezelbash-research-education-and-clinical-decisions"
VIDEO = SITE + "video-thread-lift-workshop"
THREAD = SITE + "procedure-thread-lift"
COURSE = SITE + "advanced-thread-lift-workshop-course"
SESSION = SITE + "advanced-thread-lift-workshop-tehran-1401-11"
LEGACY = SITE + "advanced-thread-lift-workshop-tehran-1403-11"
HELD = "2023-02-05"
PUBLISHED = "2025-01-19T07:01:26.523Z"
OFFICE = SITE + "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah"


def references(node, predicate):
    return [urljoin(SITE, value["@id"]) for value in pages.as_list(node.get(predicate, []))]


def check_dates(video, edition):
    # A clip published before the local day of a class cannot be footage of it.
    # Passing this test alone cannot establish where or when a clip was filmed.
    for key in references(video, "recordedAt"):
        upload = datetime.fromisoformat(pages.literal(video["uploadDate"]))
        if upload.tzinfo is None:
            raise ValueError("Missing upload time zone")
        if upload.astimezone(ZoneInfo("Asia/Tehran")).date() < date.fromisoformat(
                pages.literal(edition[key]["startDate"])):
            raise ValueError("Workshop video predates the recorded session")


class WorkshopVideo(unittest.TestCase):
    def test_corrected_passage_in_the_guide_and_biography(self):
        for file in ("index.html", BIOGRAPHY + ".html"):
            source = (ROOT / file).read_text(encoding="utf-8")
            page = pages.load_page(ROOT / file)
            node, = page.xpath('//article//time[@datetime=$day]', day=HELD)
            self.assertEqual(node.text_content(), "۱۶ بهمن ۱۴۰۱")
            self.assertNotIn(answer_layout.PREVIOUS_DATE, source)
            self.assertNotIn("2025-02-04", source)

    def test_session_and_recording_resolve_as_links(self):
        page = pages.load_page(ROOT / (WATCH + ".html"))
        actual = {(s, claim_edges.schema_key(p), kind, value)
                  for s, p, kind, _, value in claim_edges.statements(page, SITE + WATCH)}
        recording = ((VIDEO, "recordedAt", SESSION), (SESSION, "recordedIn", VIDEO),
                     (SESSION, "about", THREAD), (SESSION, "instructor", pages.DOCTOR),
                     (SESSION, "performer", pages.DOCTOR), (VIDEO, "creator", pages.DOCTOR))
        for s, k, obj in (*recording, (COURSE, "hasCourseInstance", SESSION), (COURSE, "provider", OFFICE)):
            self.assertEqual({(kind, value) for sub, key, kind, value in actual
                              if (sub, key) == (s, k)}, {("IRI", obj)})
        embedded = [(s, k, microdata.value(el, SITE + WATCH)) for _, s, props in
                    claim_edges.microdata_scopes(page, SITE + WATCH) for k, el in props]
        for s, k, obj in recording:
            self.assertEqual([v for sub, key, v in embedded if (sub, key) == (s, k)], [obj])
        self.assertIn((SESSION, "startDate", HELD), embedded)
        self.assertIn((SESSION, "startDate", "literal", HELD), actual)
        self.assertIn((VIDEO, "uploadDate", "literal", PUBLISHED), actual)

    def test_round_trip_between_workshop_and_article(self):
        page = pages.load_page(ROOT / (WATCH + ".html"))
        link, = page.xpath('//*[@id="passage-13f27caad926da6ae8f6b228"]/a[@href="/thread-lift"]')
        self.assertEqual(link.text_content(), "لیفت نخ")
        self.assertFalse(link.xpath('ancestor::a | ancestor-or-self::*[@hidden or @inert]'))
        article = pages.load_page(ROOT / "thread-lift.html")
        self.assertIn(SITE + WATCH, {urljoin(SITE, a.get("href")) for a in article.xpath(
            '//main//a[@href][not(ancestor-or-self::*[@hidden or @inert])]')})

    def test_course_video_and_instructor(self):
        def projection(slug):
            page = pages.load_page(ROOT / (slug + ".html"))
            return pages.collect_nodes(pages.active_documents(page), SITE + slug)[1]
        watch, biography = projection(WATCH), projection(BIOGRAPHY)
        physician = biography[pages.DOCTOR]
        self.assertIn(SITE + "kermanshah-university-of-medical-sciences", references(physician, "alumniOf"))
        self.assertTrue({SITE + "credential-doctor-of-medicine", SITE + "irimc-credential-167430"}
                        <= set(references(physician, "hasCredential")))
        for name in ("graph.jsonld", "graph.compact.jsonld"):
            with self.subTest(edition=name):
                nodes = strict_json.loads((ROOT / name).read_bytes())["@graph"]
                full = {urljoin(SITE, n["@id"]): n for n in nodes}
                self.assertEqual(references(full[LEGACY], "owl:sameAs"), [SESSION])
                self.assertNotIn("startDate", full[LEGACY])
                self.assertEqual(full[SESSION]["dcterms:temporal"], "2023-01-21/2023-02-19")
                for graph in (watch, biography, full):
                    video = graph[VIDEO]
                    self.assertEqual(references(video, "creator"), [pages.DOCTOR])
                    self.assertIn(pages.DOCTOR, references(video, "about"))
                    self.assertIn(SITE + "procedure-thread-lift", references(video, "about"))
                    self.assertEqual(pages.literal(video["uploadDate"]), PUBLISHED)
                    self.assertEqual(video["sameAs"], full[VIDEO]["sameAs"])
                    check_dates(video, full)
                for graph in (watch, full):
                    video, course = graph[VIDEO], graph[COURSE]
                    self.assertEqual(references(video, "recordedAt"), [SESSION])
                    self.assertEqual(references(graph[SESSION], "recordedIn"), [VIDEO])
                    self.assertEqual(references(graph[SESSION], "about"), [THREAD])
                    self.assertEqual(pages.literal(graph[SESSION]["startDate"]), HELD)
                    # Preserve the same direct subjects on the secondary player.
                    # Schema.org subjectOf is the inverse of about.
                    self.assertCountEqual(references(video, "about"),
                                          references(biography[VIDEO], "about"))
                    self.assertIn(VIDEO, references(course, "subjectOf"))
                    self.assertIn(SESSION, references(course, "hasCourseInstance"))
                    self.assertEqual(references(graph[SESSION], "instructor"), [pages.DOCTOR])
                    self.assertIn(SESSION, references(graph[pages.DOCTOR], "performerIn"))
                    self.assertIn(pages.DOCTOR, references(graph[SESSION], "performer"))
                    self.assertEqual(references(course, "provider"), [OFFICE])
                    check_dates(video, graph)
                self.assertEqual(watch[COURSE]["description"], full[COURSE]["description"])
                self.assertIn(watch[COURSE]["name"], [pages.literal(n) for n in full[COURSE]["name"]])

    def test_local_date_boundary(self):
        session = {SESSION: {"startDate": {"@value": "2025-02-04"}}}
        clip = {"recordedAt": {"@id": SESSION}, "uploadDate": "2025-02-03T20:29:59Z"}
        with self.assertRaisesRegex(ValueError, "predates"):
            check_dates(clip, session)
        check_dates(dict(clip, uploadDate="2025-02-03T20:30:00Z"), session)
        with self.assertRaisesRegex(ValueError, "time zone"):
            check_dates(dict(clip, uploadDate="2025-02-04T15:00:00"), session)
