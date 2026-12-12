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

    def test_resolved_office_page_and_personal_service_provider(self):
        page, service, offer = OFFICE + "#page", HOME + "service", HOME + "offer"
        self.edition[OFFICE]["mainEntityOfPage"] = {"@id": page}
        self.edition[page] = {"@id": page, "@type": "MedicalWebPage", "url": OFFICE,
                              "author": DOCTOR, "publisher": DOCTOR, "mainEntity": OFFICE}
        self.edition[service] = {"@id": service, "@type": "Service", "provider": DOCTOR}
        self.edition[offer] = {"@id": offer, "@type": "Offer", "offeredBy": DOCTOR}
        self.active = deepcopy(self.edition)
        self.active[page]["@type"] = "WebPage"
        self.check()
        for key, prop, wrong in ((page, "url", HOME), (page, "mainEntity", DOCTOR),
                                 (page, "author", OFFICE), (page, "publisher", OFFICE),
                                 (service, "provider", OFFICE), (offer, "offeredBy", OFFICE)):
            with self.subTest(key=key, field=prop), self.assertRaises(ValueError):
                self.active = deepcopy(self.edition)
                self.active[key][prop] = wrong
                self.check()
        self.active = deepcopy(self.edition)
        self.active.pop(page)
        with self.assertRaisesRegex(ValueError, "Unresolved office page"):
            self.check()

    def test_equivalent_links_and_localized_names(self):
        self.edition[DOCTOR]["email"] = ["mailto:doctor@example.org", "office@example.org"]
        self.active[DOCTOR]["email"] = "doctor@example.org"
        self.active[DOCTOR]["name"] = list(reversed(self.edition[DOCTOR]["name"]))
        self.active[DOCTOR]["sameAs"] = {"@id": self.edition[DOCTOR]["sameAs"]}
        self.active[OFFICE]["schema:contactPoint"] = self.active[OFFICE].pop("contactPoint")
        self.check()

    def test_unrelated_destinations_cannot_be_added_to_a_valid_profile(self):
        unknown = "https://example.org/unrelated"
        for entity, field, addition in (
            (DOCTOR, "sameAs", unknown), (OFFICE, "https://schema.org/sameAs", {"@id": unknown}),
            (DOCTOR, "http://www.w3.org/2002/07/owl#sameAs", "https://example.org/person"),
            (DOCTOR, "contactPoint", {"@type": "ContactPoint", "telephone": "+11111111111"}),
            (DOCTOR, "contactPoint", unknown), (POINT, "url", unknown),
            (DOCTOR, "potentialAction", {"@type": "CommunicateAction", "target": unknown}),
            (DOCTOR, "email", "unknown@example.org"), (OFFICE, "email", "unknown@example.org"),
        ):
            with self.subTest(entity=entity, field=field, addition=addition):
                projected = deepcopy(self.active)
                item = projected[entity]
                item[field] = ([item[field]] if field in item else []) + [addition]
                with self.assertRaises(ValueError):
                    check_pair(projected, self.edition, OFFICE)

    def test_anonymous_contact_must_match_one_documented_channel(self):
        first = {"@type": "ContactPoint", "url": "https://example.org/chat",
                 "email": "chat@example.org", "availableLanguage": ["fa", "en"]}
        second = {"@type": "ContactPoint", "url": "https://example.org/contact",
                  "email": "help@example.org"}
        self.edition[DOCTOR]["contactPoint"] = [{"@id": POINT}, first, second]
        self.check()  # A projection may omit both online contacts.
        online = {**first, "availableLanguage": "fa"}
        self.active[DOCTOR]["contactPoint"] = [online, {"@id": POINT}]
        self.check()
        online["email"] = second["email"]
        with self.assertRaisesRegex(ValueError, "contactPoint"):
            self.check()

    def test_action_preserves_roles_and_reachable_destination(self):
        key, target = HOME + "book", "https://example.org/book"
        action = {"@id": key, "@type": "CommunicateAction", "target": target,
                  "recipient": {"@id": DOCTOR}, "object": {"@id": HOME + "online"}}
        self.edition[key] = action
        self.edition[DOCTOR]["potentialAction"] = {"@id": key}
        self.check()  # A page need not publish every supported action.
        self.active[DOCTOR]["potentialAction"] = {"@id": key}
        self.active[key] = {**action, "target": {"@id": target}}
        check_pair(self.active, self.edition, OFFICE, links={target})
        with self.assertRaisesRegex(ValueError, "action link"):
            check_pair(self.active, self.edition, OFFICE, links={HOME})
        for field, value in (("target", "https://example.org/other"), ("recipient", {"@id": OFFICE}),
                             ("object", {"@id": HOME + "onsite"}), ("@type", "FollowAction")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_pair({**self.active, key: {**action, field: value}}, self.edition, OFFICE)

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
