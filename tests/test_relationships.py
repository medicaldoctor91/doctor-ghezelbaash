"""Regression probes for the physician and the separately identified practice."""
from copy import deepcopy
import unittest

from tools.relationships import DOCTOR, HOME, check_pair, check_subject, subject_pages

OFFICE = HOME + "practice"
POINT = HOME + "reception"
GEO = HOME + "coordinates"
KEY = HOME + "office-key"


class Relationships(unittest.TestCase):
    def setUp(self):
        self.edition = {
            DOCTOR: {"@id": DOCTOR, "@type": ["Person", "IndividualPhysician"],
                     "name": [{"@value": "پزشک", "@language": "fa"}, {"@value": "Doctor", "@language": "en"}],
                     "owns": [OFFICE, HOME + "another-project"], "practicesAt": OFFICE,
                     "workLocation": [OFFICE, HOME + "city"], "url": HOME,
                     "contactPoint": {"@id": POINT}, "identifier": HOME + "doctor-key",
                     "sameAs": "https://example.org/person"},
            OFFICE: {"@id": OFFICE, "@type": "PhysiciansOffice", "name": "Office",
                     "owner": DOCTOR, "founder": DOCTOR, "url": OFFICE,
                     "contactPoint": {"@id": POINT}, "identifier": KEY, "geo": GEO,
                     "sameAs": "https://example.org/practice"},
            GEO: {"@id": GEO, "latitude": {"@value": "34.3"}, "longitude": 47.1},
            POINT: {"@id": POINT, "telephone": "+10000000000"},
            KEY: {"@id": KEY, "propertyID": "Place", "value": "office"},
            HOME + "doctor-key": {"propertyID": "Person", "value": "individual"},
        }
        self.active = deepcopy(self.edition)
        self.active[DOCTOR].update(name="Doctor", owns=OFFICE, workLocation=OFFICE)
        self.active[GEO]["latitude"] = 34.3

    def check(self):
        check_pair(self.active, self.edition, OFFICE)

    def test_localized_subset_with_shared_reception(self):
        self.check()

    def test_shared_reception_does_not_imply_shared_identity(self):
        self.active[DOCTOR]["sameAs"] = "https://example.org/other"
        self.active[OFFICE]["sameAs"] = {"@id": "https://example.org/other"}
        with self.assertRaisesRegex(ValueError, "Conflicting sameAs"):
            self.check()

    def test_missing_or_forged_relationships(self):
        for subject, key, value in (
            (OFFICE, "owner", OFFICE), (OFFICE, "founder", []),
            (DOCTOR, "practicesAt", [OFFICE, HOME + "other"]), (DOCTOR, "workLocation", []),
            (DOCTOR, "worksFor", OFFICE), (OFFICE, "employee", DOCTOR),
            (OFFICE, "sameAs", "https://example.org/person"), (DOCTOR, "owl:sameAs", OFFICE),
            (OFFICE, "identifier", HOME + "doctor-key"), (KEY, "value", "individual"),
            (GEO, "longitude", 46.0), (POINT, "telephone", "+11111111111"),
            (DOCTOR, "contactPoint", {"@id": HOME + "unverified"}),
        ):
            with self.subTest(key=key):
                self.active = deepcopy(self.edition)
                self.active[subject][key] = value
                with self.assertRaises(ValueError):
                    self.check()

    def test_contact_and_profile_subjects_follow_the_edition(self):
        for kind, main, other in (("ProfilePage", DOCTOR, OFFICE), ("ContactPage", OFFICE, DOCTOR)):
            url = HOME + kind
            page = {"@id": url + "#page", "@type": kind, "url": url, "mainEntity": main}
            named = {page["@id"]: page, "unrelated": {"@type": kind, "mainEntity": "another"}}
            expected = subject_pages(named, OFFICE)[url]
            check_subject(named, expected)
            named["conflict"] = {**page, "@id": url + "#second", "mainEntity": other}
            with self.assertRaisesRegex(ValueError, "mainEntity"):
                check_subject(named, expected)


class GuideLinks(unittest.TestCase):
    def test_parent_links_and_profile_are_independent(self):
        from tools.relationships import check_guide_links
        profile, clinic, contact = HOME + 'profile', OFFICE + '#page', HOME + 'contact#page'
        edition = {
            DOCTOR: {'mainEntityOfPage': {'@id': profile}},
            profile: {'@type': 'ProfilePage', 'mainEntity': DOCTOR, 'url': HOME},
            clinic: {'@type': 'MedicalWebPage', 'url': OFFICE, 'hasPart': contact},
            contact: {'@id': contact, '@type': 'ContactPage', 'url': HOME + 'contact',
                      'mainEntity': OFFICE, 'isPartOf': clinic},
        }
        def check(named):
            check_guide_links(named[contact], named, edition, named[DOCTOR])
        check(edition)
        # A supported parent and a new resource can coexist.
        check({**edition, contact: {**edition[contact], 'isPartOf': [clinic, HOME + 'new']}})
        for key, field, replacement in [(clinic, 'url', HOME), (contact, 'isPartOf', profile),
                                        (profile, 'mainEntity', OFFICE), (DOCTOR, 'mainEntityOfPage', clinic)]:
            with self.subTest(key=key, field=field), self.assertRaises(ValueError):
                check({**edition, key: {**edition[key], field: replacement}})
