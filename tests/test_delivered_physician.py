"""Keep source authors, clinical attribution, teaching and the practice distinct."""
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
import unittest
from urllib.parse import urljoin

from tests.inline_resources import inline_resources
from tests import physician_directory as directory
from tools import claim_edges, microdata, pages, strict_json
from tools.relationships import DOCTOR, HOME, refs
from tests.test_clinical_connections import BIO_PAGE, OFFICE, check_recording, supported_skills

DIST = Path(__file__).resolve().parents[1] / "dist"


def extract(html, url):
    ld = defaultdict(set)
    for s, p, kind, v, text in claim_edges.statements(html, url):
        field = claim_edges.schema_key(p)
        # The pinned Schema.org context uses a string for url. Compare its
        # exact spelling, but require actual IRI nodes for all entity roles.
        if kind == "IRI" or (field == "url" and kind == "literal"):
            ld[s, field].add(text)
    inline = defaultdict(list)
    for subject, key, target in inline_resources(html, url):
        inline[subject, key].append(target)
    return ld, inline


def check_practice_and_care(ld, inline, local, full, url):
    for key in ("owns", "practicesAt", "workLocation", "availableService", "makesOffer"):
        ids = ld[DOCTOR, key]
        pages.require(ids == refs(local[DOCTOR], key) and ids <= refs(full[DOCTOR], key),
                      f"Unsupported local {key}")
        # Newly added links belong to a separately visible JSON-LD directory.
        # Require the exact pre-change Microdata projection, not an arbitrary
        # subset. Validate both additions and omissions against the fixed roster.
        if key == "makesOffer" and url == OFFICE:
            # The legacy consultation stays in both formats. Directory offers
            # are JSON-LD only, just like the directory's availableService.
            visit = HOME + "aesthetic-medical-consultation"
            expected = directory.services(OFFICE) | {visit}
            pages.require(Counter(inline[DOCTOR, key]) == Counter(refs(full[visit], "offers")),
                          "Consultation Microdata changed")
            pages.require(ids == {offer for s in expected for offer in refs(full[s], "offers")}
                          and len(ids) == len(expected), "Office offer set differs from its roster")
            for service in expected:
                pages.require(ld[service, "offers"] == refs(full[service], "offers")
                              and len(ld[service, "offers"]) == 1, "Wrong clinical offer")
            continue
        if key == "availableService":
            prior = directory.legacy(url)
            pages.require(ids == prior | directory.directory(url),
                          "Unsupported local availableService scope")
            if url != HOME + "filler":
                pages.require(Counter(inline[DOCTOR, key]) == Counter(prior),
                              "Unresolved physician availableService")
                continue
        # On /filler each of the four extra availableService links, even
        # alone, suppressed all 13 Rich Results Test items. Preserve those
        # exact IRIs in JSON-LD. Require the service-side attribution,
        # channel, editorial evidence and physician offer inline. Keep
        # provider and offeredBy as primary credits in Microdata.
        if key == "availableService" and ld.get((HOME + "filler#webpage", "mainEntity")):
            pages.require(ids, "Missing filler services")
            for service in ids:
                offer, = ld[service, "offers"]
                pages.require(inline[service, "provider"] == [DOCTOR]
                              and ld[service, "availableChannel"]
                              and Counter(inline[service, "availableChannel"]) == Counter(ld[service, "availableChannel"])
                              and ld[service, "subjectOf"]
                              and Counter(inline[service, "subjectOf"]) == Counter(ld[service, "subjectOf"])
                              and offer in inline[DOCTOR, "makesOffer"],
                              "Unresolved filler service attribution")
            if not inline[DOCTOR, key]:
                continue
        pages.require(Counter(inline[DOCTOR, key]) == Counter(ids), f"Unresolved physician {key}")
        if key in ("owns", "practicesAt", "workLocation"):
            pages.require(OFFICE in ids, "Missing office")
    for field in ("owner", "founder"):
        pages.require(ld[OFFICE, field] == {DOCTOR}, f"Wrong practice {field}")
    for key in ("availableService", "makesOffer"):
        pages.require(not (ld[OFFICE, key] or inline[OFFICE, key]), "Clinical credit assigned to office")
    for service in ld[DOCTOR, "availableService"]:
        if service == directory.THERAPY:
            # A therapy and its corresponding commercial Service use two IRIs.
            target = directory.VISIT
            pages.require(service in directory.directory(url)
                          and pages.types(local[service]) == {"MedicalTherapy"}
                          and not (ld[service, "provider"] or ld[service, "offers"]
                                   or ld[service, "availableChannel"])
                          and refs(full[target], "provider") == ld[target, "provider"] == {DOCTOR}
                          and ld[target, "availableChannel"] == {directory.CHANNEL}
                          and ld[directory.CHANNEL, "serviceLocation"] == {OFFICE}
                          and target in ld[directory.CHANNEL, "providesService"]
                          and local[target]["http://purl.org/dc/terms/subject"] == {"@id": service},
                          "Unresolved migraine therapy and service")
            continue
        pages.require(refs(full[service], "provider") == {DOCTOR}, "Wrong provider in edition")
        # Clinical attribution also appears on the biography. Even a procedure
        # that is a Service there must not acquire an unrelated sales offer.
        if url == BIO_PAGE.split("#")[0]:
            pages.require(not (ld[service, "offers"] or inline[service, "offers"]
                               or ld[DOCTOR, "makesOffer"] or inline[DOCTOR, "makesOffer"]),
                          "An inappropriate offer was attached to the biography")
            if "Service" in pages.types(local[service]):
                channel = directory.CHANNEL
                for subject, field, target in (
                    (service, "provider", DOCTOR),
                    (service, "availableChannel", channel),
                    (channel, "serviceLocation", OFFICE),
                ):
                    pages.require(ld[subject, field] == {target} and inline[subject, field] == [target],
                                  f"Incorrect biography {field}")
                pages.require(service in ld[channel, "providesService"]
                              and inline[channel, "providesService"].count(service) == 1,
                              "Missing reciprocal biography channel")
            else:
                pages.require(not (ld[service, "availableChannel"] or inline[service, "availableChannel"]),
                              "Channel without service attribution")
        if "Service" in pages.types(local[service]):
            pages.require(ld[service, "provider"] == {DOCTOR}, "Medical service without correct provider")
        else:
            pages.require(ld[BIO_PAGE, "mainEntity"] == {DOCTOR}
                          and pages.types(local[service]) in ({"MedicalProcedure"}, {"MedicalTherapy"})
                          and not (ld[service, "provider"] or ld[service, "offers"]
                                   or inline[service, "provider"] or inline[service, "offers"]),
                          "Incomplete service or inappropriate offer in a procedure list")
    for offer in ld[DOCTOR, "makesOffer"]:
        pages.require(ld[offer, "offeredBy"] == refs(full[offer], "offeredBy") == {DOCTOR},
                      "Wrong offer attribution")
        target, = ld[offer, "itemOffered"]
        pages.require({target} == refs(full[offer], "itemOffered") and offer in ld[target, "offers"]
                      and ld[target, "provider"] == {DOCTOR}, "Offer detached from its service")


def check_bio_link(ld, inline, url):
    pages.require({s for (s, key), targets in ld.items() if key == "subjectOf" and BIO_PAGE in targets}
                  == {DOCTOR}, "Biography must identify the physician")
    if url != HOME:
        occurrences = Counter(s for (s, key), ids in inline.items() if key == "subjectOf"
                              for identifier in ids if identifier == BIO_PAGE)
        pages.require(occurrences == Counter({DOCTOR: 1}), "Biography Microdata has wrong subject")
    pages.require(ld[BIO_PAGE, "url"] == {BIO_PAGE.split("#")[0]}
                  and ld[BIO_PAGE, "author"] == {DOCTOR}, "Unresolved biography link")


def check_teaching(html, url, ld, md, local, edition, video):
    """A link to a recording must keep its original class, teacher, date and city."""
    check_recording(local, edition, video)
    session, = ld[video, "recordedAt"]
    city, = ld[session, "location"]
    address, = ld[city, "address"]
    for source, key, target in (
        (DOCTOR, "performerIn", session), (DOCTOR, "subjectOf", video),
        (session, "recordedIn", video), (session, "performer", DOCTOR),
        (session, "instructor", DOCTOR), (session, "location", city), (city, "address", address),
    ):
        pages.require(target in ld[source, key] and md[source, key].count(target) == 1,
                      f"Missing or duplicate teaching relationship {key}")
        if source != DOCTOR:
            pages.require(ld[source, key] == {target} and md[source, key] == [target],
                          f"Conflicting teaching relationship {key}")
    fields = defaultdict(list)
    for _, subject, props in claim_edges.microdata_scopes(html, url):
        for key, element in props:
            fields[subject, key].append(microdata.value(element, url))
    for subject, key in ((session, "name"), (session, "startDate"), (city, "name"),
                         (address, "addressLocality"), (address, "addressCountry")):
        pages.require(fields[subject, key] == [local[subject][key]], f"Different workshop {key}")


def check_video_captions(html):
    """Invisible fields are still element children in the figure content model."""
    for figure in html.xpath("//figure[.//video]"):
        children = list(figure.xpath("./*"))
        captions = figure.xpath("./figcaption")
        pages.require(len(captions) == 1 and captions[0] in (children[0], children[-1]),
                      "Video figcaption must be first or last")


def check_recordings(html, url, ld, md, local, edition):
    """Require the actual linked works, without transferring the speaker's words."""
    candidates = {k for k, v in edition.items() if "VideoObject" in pages.types(v)}
    destinations = {urljoin(url, href).split("#")[0] for href in html.xpath(
        '//body//a[not(ancestor-or-self::*[@hidden or @inert or @aria-hidden="true" '
        'or self::template or self::noscript])]/@href')}
    works = {k for k in candidates if edition[k]["url"] in destinations | {url}}
    pages.require(works == candidates.intersection(local), "Recording coverage differs from visible links")
    for k in works:
        original, record = edition[k], local[k]
        # For this one article, a second link from the inline recording to
        # the physician suppressed all 13 detected items in paired Google
        # tests. Require the creator, the topic and both directions of the
        # recording link. JSON-LD must carry every role even on this page.
        compact = (url == HOME + "thread-types-and-selection"
                   and k == HOME + "video-thread-lift-workshop")
        pages.require(record["name"] == original["name"], "Different recording title")
        if compact:
            pages.require(md[k, "url"] == [original["url"]], "Incorrect inline watch page")
        for field in ("creator", "publisher", "copyrightHolder"):
            pages.require(ld[k, field] == refs(original, field) == {DOCTOR},
                          f"Incorrect recording {field}")
            if url != HOME and (not compact or field == "creator" or md[k, field]):
                pages.require(md[k, field] == [DOCTOR], f"Missing or conflicting inline {field}")
        for field in ("about", "recordedAt"):
            pages.require(ld[k, field] == refs(original, field), f"Different recording {field}")
            if url != HOME:
                expected = ld[k, field]
                if compact and field == "about" and DOCTOR not in md[k, field]:
                    expected = expected - {DOCTOR}
                pages.require(Counter(md[k, field]) == Counter(expected),
                              f"Conflicting inline {field}")
        pages.require(DOCTOR in ld[k, "about"] and k in refs(edition[DOCTOR], "subjectOf"),
                      "Unsubstantiated recording subject")
        # A patient account in a clinical article is not teaching material.
        if url == HOME or url == original["url"] or OFFICE not in ld[k, "about"]:
            pages.require(k in ld[DOCTOR, "subjectOf"], "Missing subject of recording")
            if url != HOME:
                pages.require(md[DOCTOR, "subjectOf"].count(k) == 1, "Missing inline recording")
        if url != HOME:
            continue
        watch = original["url"] + "#webpage"
        pages.require(ld[watch, "mainEntity"] == {k} and ld[k, "mainEntityOfPage"] == {watch}
                      and ld[k, "isPartOf"] == {HOME + "webpage"}, "Misdirected watch page")
        pages.require("VideoObject" in pages.types(record) and record["creator"] == {"@id": DOCTOR}
                      and "Person" in pages.types(local[DOCTOR]), "Unresolved video creator")
        for field in ("description", "thumbnailUrl", "uploadDate", "duration", "contentUrl",
                      "encodingFormat", "url", "inLanguage", "license", "identifier"):
            pages.require(pages.literal(record[field]) == pages.literal(original[field]),
                          f"Video field differs from the edition: {field}")
        media = {(urljoin(url, source), urljoin(url, el.get("data-poster", "")))
                 for el in html.xpath('//body//video[not(ancestor::template or ancestor::noscript)]')
                 for source in el.xpath('.//source/@src')}
        pages.require((record["contentUrl"], record["thumbnailUrl"]) in media,
                      "Video does not match a home player")
        for session in ld[k, "recordedAt"]:
            pages.require(session in ld[DOCTOR, "performerIn"]
                          and ld[session, "recordedIn"] == {k}
                          and ld[session, "instructor"] == ld[session, "performer"] == {DOCTOR}
                          and "CourseInstance" in pages.types(local[session]), "Unresolved class roles")
            city, = ld[session, "location"]
            address, = ld[city, "address"]
            pages.require({city} == refs(edition[session], "location")
                          and {address} == refs(edition[city], "address")
                          and local[address] == edition[address], "Different class location")
            for entity, field in ((session, "name"), (session, "startDate"), (city, "name")):
                values = {pages.literal(x) for x in pages.as_list(edition[entity][field])}
                pages.require(pages.literal(local[entity][field]) in values, f"Different class {field}")


class DeliveredPhysician(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = strict_json.loads((DIST / "graph.jsonld").read_bytes())
        cls.edition = pages.collect_nodes([source], HOME)[1]
        cls.embedded = {urljoin(HOME, node["@id"]): node for node in source["@graph"]}

    def test_source_and_practice_scope_for_every_page(self):
        for url in sorted(pages.sitemap(DIST)):
            with self.subTest(url=url):
                html = pages.load_page(DIST / ((url.removeprefix(HOME) or "index") + ".html"))
                local = pages.collect_nodes(pages.active_documents(html), url)[1]
                ld, md = extract(html, url)
                check_bio_link(ld, md, url)
                check_recordings(html, url, ld, md, local, self.edition)
                if url != HOME:
                    check_practice_and_care(ld, md, local, self.edition, url)
                video = HOME + "video-thread-lift-workshop"
                if url != HOME and video in local:
                    check_teaching(html, url, ld, md, local, self.embedded, video)
                for role in ("author", "publisher", "reviewedBy"):
                    page = HOME + "webpage" if url == HOME else url + "#webpage"
                    self.assertEqual(ld[page, role], refs(self.edition[page], role))

    def test_recording_specificity_and_teacher_are_not_interchangeable(self):
        html = pages.load_page(DIST / "index.html")
        local = pages.collect_nodes(pages.active_documents(html), HOME)[1]
        ld, md = extract(html, HOME)
        self.assertEqual(ld[HOME + "webpage", "mainEntity"], {DOCTOR})
        check_recordings(html, HOME, ld, md, local, self.edition)
        video = HOME + "video-thread-lift-workshop"
        session, = ld[video, "recordedAt"]
        for entity, role in ((video, "creator"), (video, "publisher"), (video, "copyrightHolder"),
                             (session, "instructor"), (session, "recordedIn"), (DOCTOR, "performerIn")):
            altered = deepcopy(ld)
            altered[entity, role] = {OFFICE}
            with self.subTest(role=role), self.assertRaises(ValueError):
                check_recordings(html, HOME, altered, md, local, self.edition)
        for field, value in (("uploadDate", local[session]["startDate"]), ("creator", DOCTOR)):
            altered = deepcopy(local)
            altered[video][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_recordings(html, HOME, ld, md, altered, self.edition)
        altered = deepcopy(html)
        for source in altered.xpath('//video//source[@src]'):
            source.set("src", "/unrelated.mp4")
        with self.assertRaisesRegex(ValueError, "match a home player"):
            check_recordings(altered, HOME, ld, md, local, self.edition)

    def test_video_credits_cannot_displace_a_caption(self):
        for url in sorted(pages.sitemap(DIST)):
            with self.subTest(url=url):
                html = pages.load_page(DIST / ((url.removeprefix(HOME) or "index") + ".html"))
                check_video_captions(html)
        watch = pages.load_page(DIST / "video-saeed-ghezelbash-thread-lift-workshop.html")
        figure, = watch.xpath("//figure[.//video]")
        caption, = figure.xpath("./figcaption")
        figure.insert(0, caption)
        check_video_captions(watch)
        figure.append(caption)
        check_video_captions(watch)
        figure.insert(1, caption)
        with self.assertRaisesRegex(ValueError, "figcaption"):
            check_video_captions(watch)

    def test_compact_workshop_recording_cannot_lose_or_misassign_credit(self):
        url = HOME + "thread-types-and-selection"
        html = pages.load_page(DIST / "thread-types-and-selection.html")
        local = pages.collect_nodes(pages.active_documents(html), url)[1]
        ld, md = extract(html, url)
        check_recordings(html, url, ld, md, local, self.edition)
        video = HOME + "video-thread-lift-workshop"
        for role in ("publisher", "creator", "copyrightHolder"):
            changed = deepcopy(ld)
            changed[video, role].clear()
            with self.subTest(ld=role), self.assertRaises(ValueError):
                check_recordings(html, url, changed, md, local, self.edition)
        for role, wrong in (("creator", []), ("publisher", [OFFICE]), ("copyrightHolder", [OFFICE]),
                            ("url", [HOME]), ("recordedAt", []), ("about", [DOCTOR])):
            changed = deepcopy(md)
            changed[video, role] = wrong
            with self.subTest(md=role), self.assertRaises(ValueError):
                check_recordings(html, url, ld, changed, local, self.edition)

    def test_distinguish_a_missing_link_a_duplicate_and_a_different_provider(self):
        url = HOME + "aesthetic-treatment-selection"
        html = pages.load_page(DIST / "aesthetic-treatment-selection.html")
        local = pages.collect_nodes(pages.active_documents(html), url)[1]
        ld, md = extract(html, url)
        check_practice_and_care(ld, md, local, self.edition, url)
        offer = next(iter(ld[DOCTOR, "makesOffer"]))
        service = next(iter(ld[DOCTOR, "availableService"]))
        for subject, key, values in ((DOCTOR, "owns", []), (DOCTOR, "practicesAt", [OFFICE, OFFICE]),
                                     (DOCTOR, "availableService", [offer]), (OFFICE, "makesOffer", [offer])):
            altered = deepcopy(md)
            altered[subject, key] = values
            with self.subTest(inline=key), self.assertRaises(ValueError):
                check_practice_and_care(ld, altered, local, self.edition, url)
        for subject, key in ((service, "provider"), (offer, "offeredBy"), (OFFICE, "owner")):
            altered = deepcopy(ld)
            altered[subject, key] = {OFFICE}
            with self.subTest(ld=key), self.assertRaises(ValueError):
                check_practice_and_care(altered, md, local, self.edition, url)
        md[OFFICE, "subjectOf"].append(BIO_PAGE)
        with self.assertRaisesRegex(ValueError, "Biography Microdata"):
            check_bio_link(ld, md, url)

    def test_home_profile_is_tied_to_the_published_qualifications(self):
        html = pages.load_page(DIST / "index.html")
        local = pages.collect_nodes(pages.active_documents(html), HOME)[1]
        ld, _ = extract(html, HOME)
        for field in ("hasCredential", "hasCertification"):
            self.assertEqual(ld[DOCTOR, field], refs(self.edition[DOCTOR], field))
            self.assertFalse(ld[OFFICE, field])
            for key in ld[DOCTOR, field]:
                self.assertEqual(pages.types(local[key]), pages.types(self.edition[key]))
                self.assertEqual(local[key]["name"], self.edition[key]["name"])
                if field == "hasCertification":
                    self.assertEqual(ld[key, "issuedBy"], refs(self.edition[key], "issuedBy"))
        self.assertEqual(ld[DOCTOR, "skills"], supported_skills(html, local, self.edition))
        self.assertEqual(refs(local[DOCTOR], "award"), refs(self.edition[DOCTOR], "award"))
        expected = {key for key in refs(self.edition[DOCTOR], "hasOccupation")
                    if "Occupation" in pages.types(self.edition[key])}
        self.assertEqual(ld[DOCTOR, "hasOccupation"], expected)
        self.assertFalse(ld[OFFICE, "skills"] | ld[OFFICE, "hasOccupation"])

    def test_filler_still_requires_each_direction_of_clinical_credit(self):
        url = HOME + "filler"
        html = pages.load_page(DIST / "filler.html")
        local = pages.collect_nodes(pages.active_documents(html), url)[1]
        ld, md = extract(html, url)
        check_practice_and_care(ld, md, local, self.edition, url)
        services = ld[DOCTOR, "availableService"]
        self.assertTrue(services)
        for service in services:
            for field in ("provider", "subjectOf", "availableChannel"):
                altered = deepcopy(md)
                altered[service, field] = []
                with self.subTest(service=service, field=field), self.assertRaises(ValueError):
                    check_practice_and_care(ld, altered, local, self.edition, url)
            altered = deepcopy(ld)
            altered[DOCTOR, "availableService"].remove(service)
            with self.assertRaisesRegex(ValueError, "Unsupported local availableService"):
                check_practice_and_care(altered, md, local, self.edition, url)
        altered = deepcopy(md)
        altered[DOCTOR, "availableService"] = [next(iter(services)), OFFICE]
        with self.assertRaisesRegex(ValueError, "Unresolved physician availableService"):
            check_practice_and_care(ld, altered, local, self.edition, url)

    def test_biography_projects_the_existing_training_and_sources(self):
        url = BIO_PAGE.split("#")[0]
        html = pages.load_page(DIST / (url.removeprefix(HOME) + ".html"))
        local = pages.collect_nodes(pages.active_documents(html), url)[1]
        ld, md = extract(html, url)
        video = HOME + "video-thread-lift-workshop"
        check_recording(local, self.embedded, video)
        session, = ld[video, "recordedAt"]
        self.assertIn(session, ld[DOCTOR, "performerIn"])
        self.assertEqual(ld[session, "instructor"], {DOCTOR})
        self.assertEqual(ld[session, "recordedIn"], {video})
        self.assertIn(video, ld[DOCTOR, "subjectOf"])
        self.assertIn(video, ld[BIO_PAGE, "video"])
        check_practice_and_care(ld, md, local, self.edition, url)
        self.assertTrue(ld[DOCTOR, "availableService"])
        for procedure in sorted(ld[DOCTOR, "availableService"]):
            with self.subTest(service=procedure):
                altered = deepcopy(ld)
                altered[procedure, "offers"] = {HOME + "unrelated-offer"}
                with self.assertRaisesRegex(ValueError, "inappropriate offer"):
                    check_practice_and_care(altered, md, local, self.edition, url)
                altered_inline = deepcopy(md)
                altered_inline[procedure, "offers"] = [HOME + "unrelated-offer"]
                with self.assertRaisesRegex(ValueError, "inappropriate offer"):
                    check_practice_and_care(ld, altered_inline, local, self.edition, url)
        for subject, fields in ((BIO_PAGE, ("citation", "video")),
                                (DOCTOR, ("skills", "hasOfferCatalog", "hasCredential",
                                          "hasOccupation", "subjectOf"))):
            for field in fields:
                self.assertTrue(ld[subject, field])
                self.assertCountEqual(md[subject, field], ld[subject, field])
        check_teaching(html, url, ld, md, local, self.embedded, video)
        for field, values in (("instructor", [OFFICE]), ("performer", [DOCTOR, OFFICE]),
                              ("recordedIn", []), ("location", [])):
            changed = deepcopy(md)
            changed[session, field] = values
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_teaching(html, url, ld, changed, local, self.embedded, video)
        missing = deepcopy(html)
        start, = missing.xpath('//*[@itemid=$event]/meta[@itemprop="startDate"]', event=session)
        start.getparent().remove(start)
        with self.assertRaisesRegex(ValueError, "Different workshop startDate"):
            check_teaching(missing, url, ld, md, local, self.embedded, video)
