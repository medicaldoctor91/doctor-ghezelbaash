"""Keep the teaching credit independent of the date of a specific class."""
from datetime import date, datetime
from pathlib import Path
import unittest
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

from tools import pages, strict_json

ROOT = Path(__file__).resolve().parents[1] / "dist"
SITE = pages.ORIGIN + "/"
WATCH = "video-saeed-ghezelbash-thread-lift-workshop"
BIOGRAPHY = "saeed-ghezelbash-research-education-and-clinical-decisions"
VIDEO = SITE + "video-thread-lift-workshop"
COURSE = SITE + "advanced-thread-lift-workshop-course"
SESSION = SITE + "advanced-thread-lift-workshop-tehran-1403-11"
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
    def test_course_video_and_instructor(self):
        projections = []
        for slug in (WATCH, BIOGRAPHY):
            page = pages.load_page(ROOT / (slug + ".html"))
            projections.append({n["@id"]: n for doc in pages.active_documents(page)
                                for n in doc["@graph"] if "@id" in n})
        for name in ("graph.jsonld", "graph.compact.jsonld"):
            with self.subTest(edition=name):
                nodes = strict_json.loads((ROOT / name).read_bytes())["@graph"]
                full = {urljoin(SITE, n["@id"]): n for n in nodes}
                for graph in (*projections, full):
                    video, course = graph[VIDEO], graph[COURSE]
                    self.assertEqual(references(video, "creator"), [pages.DOCTOR])
                    self.assertIn(pages.DOCTOR, references(video, "about"))
                    self.assertIn(SITE + "procedure-thread-lift", references(video, "about"))
                    self.assertIn(COURSE, references(video, "about"))
                    self.assertIn(VIDEO, references(course, "subjectOf"))
                    self.assertIn(SESSION, references(course, "hasCourseInstance"))
                    self.assertEqual(references(graph[SESSION], "instructor"), [pages.DOCTOR])
                    self.assertIn(SESSION, references(graph[pages.DOCTOR], "performerIn"))
                    self.assertIn(pages.DOCTOR, references(graph[SESSION], "performer"))
                    self.assertEqual(references(course, "provider"), [OFFICE])
                    check_dates(video, full)
                for local in projections:
                    self.assertEqual(local[VIDEO]["uploadDate"], pages.literal(full[VIDEO]["uploadDate"]))
                    self.assertEqual(local[VIDEO]["sameAs"], full[VIDEO]["sameAs"])
                    self.assertEqual(local[COURSE]["description"], full[COURSE]["description"])
                    self.assertIn(local[COURSE]["name"], [pages.literal(n) for n in full[COURSE]["name"]])

    def test_local_date_boundary(self):
        session = {SESSION: {"startDate": {"@value": "2025-02-04"}}}
        clip = {"recordedAt": {"@id": SESSION}, "uploadDate": "2025-02-03T20:29:59Z"}
        with self.assertRaisesRegex(ValueError, "predates"):
            check_dates(clip, session)
        check_dates(dict(clip, uploadDate="2025-02-03T20:30:00Z"), session)
        with self.assertRaisesRegex(ValueError, "time zone"):
            check_dates(dict(clip, uploadDate="2025-02-04T15:00:00"), session)
