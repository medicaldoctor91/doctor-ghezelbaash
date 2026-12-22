"""Follow the physician's knowledge, biography and teaching links in delivered pages."""
from copy import deepcopy
from functools import lru_cache
from json import dumps
from pathlib import Path
import unittest
from urllib.parse import urldefrag, urljoin

from lxml import html

from tests.inline_resources import inline_resources
from tools import claim_edges, microdata, pages, strict_json
from tools.relationships import DOCTOR, HOME
from tests.test_section_redirects import section_rules

ROOT = Path(__file__).resolve().parents[1] / "dist"
BIO = HOME + "saeed-ghezelbash-research-education-and-clinical-decisions"
OFFICE = HOME + "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah"
CONTACT = HOME + "saeed-ghezelbash-clinic-contact-and-location"
TOXIN = HOME + "biomedical-concept-botulinum-toxin-a"
BIO_PAGE = BIO + "#webpage"
REVIEW_LINKS = (
    "aesthetic-treatment-comparison", "botox", "botox-for-jaw-neck-body-and-hyperhidrosis",
    "botox-mechanism-indications-and-limitations", "chin-jawline-and-facial-contouring",
    "filler", "hyaluronidase-filler-dissolution-limitations", "mesobotox-and-borderline-treatments",
    "subcision-for-tethered-acne-scars", "thread-lift",
)
VISIBLE = ('not(ancestor-or-self::*[@hidden or @inert or @aria-hidden="true" or '
           'self::template or self::noscript or @style])')


def resources(node, field):
    return {urljoin(HOME, v["@id"]) for v in pages.as_list(node.get(field, []))
            if isinstance(v, dict) and "@id" in v}


def destinations(doc, url):
    return {urljoin(url, a.get("href")) for a in doc.xpath(f'//body//a[@href][{VISIBLE}]')
            if a.text_content().strip() or a.xpath('.//img[@alt]')}


def inline(doc, url, subject, key):
    return {obj for s, field, obj in inline_resources(doc, url) if s == subject and field == key}


@lru_cache(None)
def page(url):
    doc = pages.load_page(ROOT / ((url[len(HOME):] or "index") + ".html"))
    _, nodes = pages.collect_nodes(pages.active_documents(doc), url)
    # The compact node view drops local contexts. Resolve only resource
    # predicates for which the expanded graph proves the exact IRI.
    checked = check_named_links(doc, url, nodes)
    for subject, field, value in checked:
        node = nodes[subject]
        values = pages.as_list(node[field])
        resolved = [{"@id": v} if v == value else v for v in values]
        node[field] = resolved if isinstance(node[field], list) else resolved[0]
    return doc, nodes


def check_topics(linked, embedded, known, local):
    pages.require(linked and linked == embedded, "Missing or inconsistent knowledge terms")
    pages.require(linked <= known & local, "Topic outside physician or page scope")


def supported_skills(doc, nodes, edition):
    """Distinguish a local assessment term from a skill evidenced by a related work or credential."""
    def credited(graph, source):
        return (source in resources(graph[DOCTOR], "hasCredential")
                or DOCTOR in resources(graph[source], "author") | resources(graph[source], "creator")
                or DOCTOR in resources(graph[source], "instructor") & resources(graph[source], "performer"))

    skills = resources(edition[DOCTOR], "skills")
    topics = resources(nodes[DOCTOR], "knowsAbout")
    result = skills & topics
    for topic in topics:
        for skill in skills & resources(edition[topic], "dcterms:relation"):
            if topic not in resources(edition[skill], "dcterms:relation"):
                continue
            sources = resources(edition[skill], "supportedBy") & nodes.keys()
            if not any(skill in resources(edition[s], "supports") and credited(edition, s)
                       and credited(nodes, s) for s in sources):
                continue
            # A general filler guide and an injectables credential alone do
            # not establish coverage of this particular material.
            if skill == HOME + "skill-hyaluronic-acid-dermal-filler-injection" and not doc.xpath(
                    f'//main//text()[{VISIBLE}][contains(., "هیالورونیک")]'):
                continue
            result.add(skill)
    return result


def check_biography(doc, url, nodes, expected):
    subjects = {s for s, node in nodes.items() if BIO_PAGE in resources(node, "subjectOf")}
    # Preserve the actual person-to-biography Microdata link as well as its LD counterpart.
    micro_bio = [s for _, s, props in claim_edges.microdata_scopes(doc, url)
                 for prop, el in props if (claim_edges.schema_key(prop) or prop) == "subjectOf"
                 and microdata.is_link(el) and microdata.value(el, url) == BIO_PAGE]
    pages.require(micro_bio == [DOCTOR], "Biography must describe the physician in Microdata")
    occurrences = [(s, obj) for s, key, obj in inline_resources(doc, url) if key == "subjectOf"]
    pages.require(subjects == {DOCTOR} and [s for s, obj in occurrences if obj == BIO_PAGE] == [DOCTOR],
                  "Biography must describe the physician once in each format")
    for values in (resources(nodes[DOCTOR], "subjectOf"), {v for s, v in occurrences if s == DOCTOR}):
        pages.require(expected <= values and BIO not in values, "Missing or misdirected physician subject")
    pages.require(nodes[BIO_PAGE]["url"] == BIO and resources(nodes[BIO_PAGE], "author") == {DOCTOR},
                  "Unresolved physician biography")


def check_named_links(doc, url, nodes):
    """A local URL in a relationship must still expand to a resource, not text."""
    fields = {"isPartOf", "mainEntityOfPage", "providesService", "subjectOf",
              "availableService", "makesOffer", "practicesAt", "owns", "workLocation", "about",
              "knowsAbout", "skills", "hasPart", "availableChannel", "offers", "itemOffered",
              "serviceLocation"}
    expected = {(subject, field, ref) for subject, node in nodes.items()
                for field in fields.intersection(node) for ref in pages.as_list(node[field])
                if isinstance(ref, str) and ref.startswith(HOME)}
    if expected:
        links = set()
        for subject, pred, kind, obj, lexical in claim_edges.statements(doc, url):
            key = claim_edges.schema_key(pred)
            if kind == "IRI":
                links.add((subject, key, obj))
            elif kind == "literal":
                pages.require((subject, key, lexical) not in expected, "Unresolved compact literal")
        pages.require(expected <= links, f"Unresolved compact relationships on {url}: {expected - links}")
    return expected


def check_recording(nodes, edition, video):
    """Resolve the historic class locally, without claiming a new event or venue."""
    key, = resources(edition[video], "recordedAt")
    original, session = edition[key], nodes.get(key, {})
    pages.require("CourseInstance" in pages.types(session), "Unresolved recordedAt")
    names = {pages.literal(value) for value in pages.as_list(original["name"])}
    pages.require(session.get("name") in names and
                  session.get("startDate") == pages.literal(original["startDate"]),
                  "Different class name or day")
    for field in ("instructor", "performer", "recordedIn", "about", "location"):
        pages.require(resources(session, field) == resources(original, field),
                      f"Incorrect local workshop {field}")
    place, = resources(original, "location")
    city = nodes.get(place, {})
    labels = {pages.literal(value) for value in pages.as_list(edition[place]["name"])}
    pages.require("City" in pages.types(city) and city.get("name") in labels,
                  "Unresolved workshop city")
    address = edition[place]["address"]
    pages.require(resources(city, "address") == {address["@id"]} and
                  nodes.get(address["@id"]) == address, "Different workshop address")


class ClinicalConnections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = strict_json.loads((ROOT / "graph.jsonld").read_bytes())
        cls.edition = {urljoin(HOME, n["@id"]): n for n in source["@graph"]}
        cls.known = resources(cls.edition[DOCTOR], "knowsAbout")
        cls.articles = {key.removesuffix("#article") for key, node in cls.edition.items()
                        if key.endswith("#article") and "Article" in pages.types(node)}

    @classmethod
    def tearDownClass(cls):
        page.cache_clear()

    def test_compact_links_reject_url_literals_and_rebound_predicates(self):
        def check(term):
            data = {"@context": ["https://schema.org", {"owns": term}],
                    "@id": DOCTOR, "@type": "Person", "owns": OFFICE}
            doc = html.document_fromstring(
                f'<script type="application/ld+json">{dumps(data)}</script>')
            _, nodes = pages.collect_nodes(pages.active_documents(doc), HOME)
            check_named_links(doc, HOME, nodes)

        prop = "http://schema.org/owns"
        check({"@id": prop, "@type": "@id"})
        for invalid in (prop, {"@id": "http://schema.org/about", "@type": "@id"},
                        {"@id": "https://example.org/owns", "@type": "@id"}):
            with self.subTest(term=invalid), self.assertRaisesRegex(ValueError, "Unresolved compact"):
                check(invalid)

    def test_authored_topics_are_local_and_supported_in_both_formats(self):
        self.assertTrue(self.articles and self.articles <= pages.sitemap(ROOT))
        for url in sorted(self.articles):
            doc, nodes = page(url)
            article, webpage = url + "#article", url + "#webpage"
            with self.subTest(page=url):
                check_named_links(doc, url, nodes)
                self.assertIn("Article", pages.types(nodes[article]))
                self.assertEqual(resources(self.edition[article], "author"), {DOCTOR})
                self.assertEqual(resources(nodes[article], "author"), {DOCTOR})
                self.assertEqual(inline(doc, url, article, "author"), {DOCTOR})
                # The Kurdish patient account concerns the physician and office.
                # Only recordings about an article's clinical subject belong here.
                recordings = {key for key, node in nodes.items() if DOCTOR in resources(node, "creator")
                              and DOCTOR in resources(node, "about")
                              and resources(node, "about") & resources(nodes[DOCTOR], "knowsAbout")
                              and key in resources(self.edition[DOCTOR], "subjectOf")}
                check_biography(doc, url, nodes, recordings | {BIO_PAGE})
                local = resources(nodes[article], "about") & resources(nodes[webpage], "about")
                published = resources(self.edition[article], "about") & resources(self.edition[webpage], "about")
                self.assertIn(BIO, destinations(doc, url))
                topics = resources(nodes[DOCTOR], "knowsAbout")
                check_topics(topics, inline(doc, url, DOCTOR, "knowsAbout"),
                             self.known, local & published & nodes.keys())
                self.assertFalse(topics & resources(nodes[OFFICE], "knowsAbout"))
                for subject in topics:
                    if "Service" in pages.types(nodes[subject]):
                        for edition in (nodes, self.edition):
                            self.assertEqual(resources(edition[subject], "provider"), {DOCTOR})

    def test_do_not_expand_an_educational_mention_into_unrelated_knowledge(self):
        for slug, term in (("hand-rejuvenation", "hand-fat-grafting"),
                           ("prp-for-skin-and-hair", "prp-under-eye"),
                           ("chin-jawline-and-facial-contouring", "filler-chin")):
            url, item = HOME + slug, HOME + "procedure-" + term
            doc, nodes = page(url)
            self.assertNotIn(item, resources(nodes[DOCTOR], "knowsAbout"))
            self.assertNotIn(item, inline(doc, url, DOCTOR, "knowsAbout"))

    def test_skills_have_their_own_scope_and_local_source(self):
        workshop = self.edition[HOME + "video-thread-lift-workshop"]["url"]
        for url in sorted(self.articles | {workshop}):
            doc, nodes = page(url)
            with self.subTest(page=url):
                expected = supported_skills(doc, nodes, self.edition)
                self.assertEqual(resources(nodes[DOCTOR], "skills"), expected)
                self.assertEqual(inline(doc, url, DOCTOR, "skills"), expected)
                self.assertFalse(resources(nodes[OFFICE], "skills") | inline(doc, url, OFFICE, "skills"))
                for key in expected:
                    self.assertIn("DefinedTerm", pages.types(nodes[key]))
                    self.assertEqual(nodes[key]["termCode"], self.edition[key]["termCode"])
                    self.assertEqual(resources(nodes[key], "inDefinedTermSet"),
                                     resources(self.edition[key], "inDefinedTermSet"))
                    self.assertIn(nodes[key]["name"], [pages.literal(v) for v in self.edition[key]["name"]])

    def test_credential_alone_or_one_way_evidence_cannot_extend_a_skill(self):
        doc, nodes = page(HOME + "facial-filler-by-anatomic-area-and-cause")
        self.assertEqual(supported_skills(doc, nodes, self.edition), {HOME + "skill-dermal-filler-injection"})
        doc, nodes = page(HOME + "botox-complications-longevity-and-aftercare")
        skill = HOME + "skill-botulinum-toxin-treatment-planning"
        work = HOME + "wikiversity-individualized-botulinum-toxin-focused-review"
        topic = HOME + "procedure-botulinum-toxin-aesthetic-treatment"
        self.assertIn(skill, supported_skills(doc, nodes, self.edition))
        for key, prop in ((topic, "dcterms:relation"), (skill, "dcterms:relation"),
                          (work, "supports"), (skill, "supportedBy"), (work, "author")):
            broken = {**self.edition, key: {**self.edition[key], prop: []}}
            with self.subTest(node=key, field=prop):
                self.assertNotIn(skill, supported_skills(doc, nodes, broken))
        anonymous = {**nodes, work: {**nodes[work], "author": []}}
        self.assertNotIn(skill, supported_skills(doc, anonymous, self.edition))

    def test_reject_missing_contradictory_and_out_of_scope_topics(self):
        url = HOME + "active-acne"
        doc, nodes = page(url)
        local = resources(nodes[url + "#article"], "about") & resources(nodes[url + "#webpage"], "about")
        topic = inline(doc, url, DOCTOR, "knowsAbout")
        check_topics(resources(nodes[DOCTOR], "knowsAbout"), topic, self.known, local)
        unrelated = {HOME + "procedure-thread-lift"}
        self.assertTrue(unrelated <= self.known and unrelated.isdisjoint(local))
        for ld, md, known in ((set(), set(), self.known), (topic, set(), self.known),
                              (unrelated, topic, self.known), (topic, topic, self.known - topic),
                              (unrelated, unrelated, self.known)):
            with self.subTest(ld=ld, md=md), self.assertRaises(ValueError):
                check_topics(ld, md, known, local)

    def test_biography_and_practice_reachable_from_pages_and_redirects(self):
        public = pages.sitemap(ROOT)
        landings = {urljoin(HOME, dest.split("#")[0]) for _, dest, _, _ in section_rules()}
        self.assertTrue(landings and landings <= public)
        for url in public:
            with self.subTest(page=url):
                doc, _ = page(url)
                links = {urldefrag(t).url for t in destinations(doc, url)} - {url}
                for target in (BIO, OFFICE):
                    if url != target:
                        self.assertIn(target, links)
                if url in landings:
                    self.assertIn(BIO, links | {url})
                    self.assertIn(OFFICE, links | {url})
                anchors = doc.xpath("//footer/address/strong/a")
                self.assertEqual(len({a.get("href") for a in anchors}), len(anchors))
                self.assertTrue(all(a.xpath(VISIBLE) and set(a.attrib) == {"href"} for a in anchors))
                if url == HOME:
                    self.assertFalse(anchors)

    def test_author_and_reviewer_keep_distinct_destinations_without_a_base_checkout(self):
        for slug in REVIEW_LINKS:
            url = HOME + slug
            doc, nodes = page(url)
            with self.subTest(page=url):
                self.assertEqual(resources(nodes[url + "#webpage"], "reviewedBy"), {DOCTOR})
                authors = doc.xpath('//a[contains(concat(" ", normalize-space(@rel), " "), " author ")]')
                self.assertEqual(len(authors), 1)
                for role, href in (("author", HOME), ("reviewedBy", BIO[len(pages.ORIGIN):])):
                    scope, = doc.xpath('//*[@data-medical-trust=$page]/span[@data-trust-property=$role]',
                                       page=url + "#webpage", role=role)
                    self.assertIn(role, scope.get("itemprop", "").split())
                    self.assertIn("itemscope", scope.attrib)
                    self.assertEqual(scope.get("itemid"), DOCTOR)
                    self.assertEqual(scope.get("data-entity-id"), DOCTOR)
                    link, = scope.xpath(".//a")
                    self.assertIs(link.getparent(), scope)
                    self.assertTrue(link.xpath(VISIBLE))
                    self.assertEqual(link.text_content(), "دکتر سعید قزلباش")
                    self.assertEqual(link.get("href"), href)
                    if role == "author":
                        self.assertEqual([link], authors)
                    else:
                        self.assertEqual(set(link.attrib), {"href"})

    def test_biography_does_not_replace_a_recording_or_move_to_the_office(self):
        url = HOME + "thread-lift"
        doc, nodes = page(url)
        video = HOME + "video-thread-lift-workshop"
        expected = {BIO_PAGE, video}
        check_biography(doc, url, nodes, expected)
        for fault in ("video", "fragment", "office", "scope", "md-video"):
            altered, graph = deepcopy(doc), deepcopy(nodes)
            if fault == "video":
                graph[DOCTOR]["subjectOf"] = {"@id": BIO_PAGE}
            elif fault == "fragment":
                graph[DOCTOR]["subjectOf"] = [{"@id": BIO}, {"@id": video}]
            elif fault == "office":
                graph[OFFICE]["subjectOf"] = {"@id": BIO_PAGE}
            else:
                target = video if fault == "md-video" else BIO_PAGE
                link, = altered.xpath('//link[@itemprop="subjectOf" and @href=$target] | '
                                      '//span[@property="https://schema.org/subjectOf" and @resource=$target]',
                                      target=target)
                if fault == "md-video":
                    link.drop_tree()
                else:
                    link.getparent().set("itemid", OFFICE)
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                check_biography(altered, url, graph, expected)

    def test_practice_and_booking_link_to_the_physician(self):
        _, bio = page(BIO)
        self.assertEqual(resources(bio[BIO + "#webpage"], "mainEntity"), {DOCTOR})
        self.assertIn(BIO + "#webpage", resources(self.edition[DOCTOR], "subjectOf"))
        for url in (OFFICE, CONTACT):
            doc, nodes = page(url)
            self.assertIn(BIO, destinations(doc, url))
            self.assertIn(BIO + "#webpage", resources(nodes[DOCTOR], "subjectOf"))
            self.assertIn(BIO + "#webpage", inline(doc, url, DOCTOR, "subjectOf"))
            self.assertEqual(nodes[BIO + "#webpage"]["url"], BIO)
            self.assertEqual(resources(nodes[BIO + "#webpage"], "author"), {DOCTOR})
            self.assertEqual(resources(nodes[url + "#webpage"], "mainEntity"), {OFFICE})
            self.assertNotIn(BIO + "#webpage", resources(nodes[OFFICE], "subjectOf"))
        office, _ = page(OFFICE)
        self.assertEqual(office.xpath('//p[@itemprop="about" and @itemid=$doctor]'
                                      '/span[@itemprop="name"]/a/@href', doctor=DOCTOR),
                         ["/#saeed-ghezelbash"])
        self.assertEqual(len(page(HOME)[0].xpath('//h1[@id="saeed-ghezelbash"]')), 1)

    def test_related_reading_preserves_the_work_and_its_status(self):
        biography, profile = page(BIO)
        for target in (HOME + "botox", HOME + "thread-lift-pre-treatment-assessment"):
            self.assertIn(target, destinations(biography, BIO))
            self.assertIn(target, inline(biography, BIO, BIO + "#webpage", "relatedLink"))
            self.assertIn(target, resources(profile[BIO + "#webpage"], "relatedLink"))
        for slug, work in (("botox", "botulinum-toxin-aesthetic-medicine"),
                           ("botox-pre-injection-clinical-assessment",
                            "facial-assessment-before-aesthetic-botulinum-toxin"),
                           ("botox-complications-longevity-and-aftercare",
                            "individualized-botulinum-toxin-focused-review")):
            url, key = HOME + slug, HOME + "wikiversity-" + work
            with self.subTest(page=url):
                doc, nodes = page(url)
                original = self.edition[key]
                target = original["url"]
                self.assertIn(target, destinations(biography, BIO))
                self.assertIn(target, destinations(doc, url))
                self.assertIn(target, inline(doc, url, url + "#webpage", "relatedLink"))
                self.assertIn(target, resources(nodes[url + "#webpage"], "relatedLink"))
                self.assertEqual(resources(nodes[key], "url"), {target})
                self.assertEqual(resources(nodes[key], "author"), {DOCTOR})
                self.assertEqual(resources(original, "author"), {DOCTOR})
                self.assertIn(TOXIN, resources(original, "about"))
                self.assertIn(TOXIN, resources(nodes[key], "about"))
                self.assertIn(key, resources(nodes[TOXIN], "subjectOf"))
                for field in ("creativeWorkStatus", "learningResourceType"):
                    self.assertEqual(nodes[key].get(field), original.get(field))
                    self.assertEqual(nodes[key].get(field), profile[key].get(field))
                self.assertFalse(doc.xpath('//*[@itemprop="acceptedAnswer"]//a[@href=$url]', url=target))
                self.assertFalse(any(key in resources(n, "citation") for n in nodes.values()))

    def test_recording_rejects_dangling_and_misattributed_classes(self):
        video = HOME + "video-thread-lift-workshop"
        key, = resources(self.edition[video], "recordedAt")
        place, = resources(self.edition[key], "location")
        address = self.edition[place]["address"]["@id"]
        _, nodes = page(HOME + "thread-lift")
        check_recording(nodes, self.edition, video)
        for subject, field, bad in ((key, "@type", "Thing"), (key, "name", ""),
                                    (key, "instructor", {"@id": OFFICE}),
                                    (key, "startDate", "2025-01-19"),
                                    (key, "location", {"@id": OFFICE}),
                                    (address, "addressLocality", "کرمانشاه")):
            broken = deepcopy(nodes)
            broken[subject][field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_recording(broken, self.edition, video)

    def test_clinical_topics_reach_the_recording_and_its_creator(self):
        for video in ("video-thread-lift-workshop", "video-subcision-technique",
                      "video-jalupro-vs-profhilo"):
            key = HOME + video
            recording = self.edition[key]
            watch = recording["url"]
            topics = resources(recording, "about") - {DOCTOR}
            self.assertTrue(topics and topics <= self.known)
            self.assertIn(key, resources(self.edition[DOCTOR], "subjectOf"))
            for url in sorted(pages.sitemap(ROOT)):
                doc, nodes = page(url)
                if url != watch:
                    article = nodes.get(url + "#article", {})
                    if not topics <= resources(article, "about"):
                        continue
                    self.assertIn(watch, destinations(doc, url))
                with self.subTest(page=url, video=video):
                    self.assertEqual(resources(nodes[key], "creator"), {DOCTOR})
                    self.assertIn(key, resources(nodes[DOCTOR], "subjectOf"))
                    self.assertIn(key, inline(doc, url, DOCTOR, "subjectOf"))
                    self.assertTrue(topics <= resources(nodes[DOCTOR], "knowsAbout"))
                    self.assertTrue(topics <= inline(doc, url, DOCTOR, "knowsAbout"))
                    self.assertEqual(resources(nodes[key], "about"), topics | {DOCTOR})
                    for topic in topics:
                        self.assertIn(key, resources(self.edition[topic], "subjectOf"))
                        self.assertIn(key, resources(nodes[topic], "subjectOf"))
                    if video == "video-thread-lift-workshop":
                        self.assertEqual(resources(nodes[key], "recordedAt"),
                                         resources(recording, "recordedAt"))
                        check_recording(nodes, self.edition, key)
                        if url != watch:
                            self.assertNotIn("VideoObject", pages.types(nodes[key]))
