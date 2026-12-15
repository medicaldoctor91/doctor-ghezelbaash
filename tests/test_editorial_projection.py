"""Check that page-local statements refer to the right work, topic and media file."""
from copy import deepcopy
import json
from pathlib import Path
import re
import unicodedata
import unittest
from urllib.parse import unquote, urljoin

from lxml import html

from tools import claim_edges, microdata, pages
from tools.relationships import HOME, check_names, refs


ROOT = Path(__file__).resolve().parents[1] / "dist"


def projection(slug):
    url = HOME + slug
    doc = pages.load_page(ROOT / (slug + ".html"))
    _, nodes = pages.collect_nodes(pages.active_documents(doc), url)
    return url, doc, nodes


def gastric_label(value):
    text = unicodedata.normalize("NFKD", unquote(str(value)))
    text = "".join(c for c in text if not unicodedata.combining(c) and c not in "ـ\u200c\u200d")
    return re.search(r"gastric|stomach|معده", text, re.I)


def check_gastric_boundary(doc, url, edition):
    """A question about gastric Botox must not turn into a service or offer."""
    edges = [(s, "type" if p == claim_edges.RDF_TYPE else claim_edges.schema_key(p),
              value if kind == "blank node" else lexical)
             for s, p, kind, value, lexical in claim_edges.statements(doc, url)]
    ids = {e.get("id"): e for e in doc.xpath("//*[@id]")}
    for scope in doc.xpath("//*[@itemscope and not(ancestor::template or ancestor::noscript)]"):
        key = microdata.value(scope, url) if scope.get("itemid") else scope
        edges.extend((key, "type", t) for t in scope.get("itemtype", "").split())
        for prop, el in microdata.properties(scope, ids):
            obj = el if "itemscope" in el.attrib and not el.get("itemid") else microdata.value(el, url)
            edges.append((key, claim_edges.schema_key(prop) or prop, obj))

    linked = {"availableService", "providesService", "makesOffer", "itemOffered", "offers"}
    described = {"name", "alternateName", "url", "serviceType"}
    commercial = {s for s, p, o in edges if p in {"provider", "offeredBy", "offers", "itemOffered"}
                  or (p == "type" and claim_edges.schema_key(o) in {"Service", "Offer"})}
    commercial.update(o for s, p, o in edges if p in linked)
    labels = [o for s, p, o in edges if s in commercial and p in described]
    for term in [*commercial, *labels]:
        if gastric_label(term):
            raise ValueError("Gastric Botox misrepresented as a service")
    # A description can also state an exclusion. Check the actual source
    # instead of treating a keyword anywhere in the copy as an offer.
    for subject, prop, text in edges:
        if subject in commercial and prop == "description" and gastric_label(text):
            if text not in refs(edition.get(subject, {}), "description"):
                raise ValueError("Gastric Botox in an unverified commercial description")


class EditorialProjection(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = json.loads((ROOT / "graph.jsonld").read_bytes())
        _, cls.edition = pages.collect_nodes([source], HOME)

    def test_clinic_destinations_use_the_linked_page_titles(self):
        url, doc, nodes = projection("dr-saeed-ghezelbash-aesthetic-clinic-kermanshah")
        for slug in ("saeed-ghezelbash-clinic-contact-and-location", "out-of-town-aesthetic-patients-iran"):
            key = HOME + slug + "#webpage"
            self.assertIn(key, refs(nodes[url + "#webpage"], "hasPart"))
            self.assertLessEqual(pages.types(self.edition[key]), pages.types(nodes[key]))
            for prop in ("name", "inLanguage"):
                self.assertEqual(refs(nodes[key], prop), refs(self.edition[key], prop))
            title, = refs(nodes[key], "name")
            self.assertIn(title, [a.text_content().strip() for a in doc.xpath("//body//a[@href]")
                                  if urljoin(url, a.get("href")) == HOME + slug])

    def test_biography_identifiers_resolve_to_the_cited_work(self):
        url, doc, nodes = projection("saeed-ghezelbash-research-education-and-clinical-decisions")
        links = {urljoin(url, href) for href in doc.xpath("//body//a/@href")}
        for slug, kind in (("article-omega-3-bipolar-i-2016", "PMID"),
                           ("presentation-attachment-style-dissociative-depression-2017", "ResearchGate publication ID"),
                           ("article-mdd-attachment-dissociation-trauma-2021", "DOI")):
            work = HOME + slug
            self.assertIn(work, refs(nodes[url + "#webpage"], "citation"))
            expected, = [key for key in refs(self.edition[work], "identifier")
                         if kind in refs(self.edition[key], "propertyID")]
            self.assertIn(expected, refs(nodes[work], "identifier"))
            self.assertIn("PropertyValue", pages.types(nodes[expected]))
            for prop in ("propertyID", "value", "url"):
                self.assertEqual(refs(nodes[expected], prop), refs(self.edition[expected], prop))
            self.assertTrue(refs(nodes[expected], "url") & links & refs(nodes[work], "sameAs"))

    def test_page_subjects_and_educational_mentions(self):
        # Minimum examples guard each projection without freezing global counts.
        samples = {
            "aesthetic-treatment-selection": (),
            "botox": ("topic-botox-neurology-context", "topic-botox-migraine-context",
                      "procedure-botox-lip-flip"),
            "filler": ("procedure-filler-lips", "procedure-filler-under-eye"),
            "thread-types-and-selection": ("procedure-thread-pdo", "procedure-thread-plla", "procedure-thread-pcl"),
            "buccal-fat-removal-facial-fullness-assessment": (),
            "acne-pigmentation-and-scars": ("procedure-active-acne", "procedure-acne-scar-evaluation"),
            "skin-rejuvenation": ("procedure-mesogel",),
            "aesthetic-guide-en": ("procedure-thread-lift", "procedure-blepharoplasty"),
        }
        sections = {
            "botox": ("procedure-botulinum-toxin-aesthetic-treatment", "biomedical-concept-botulinum-toxin-a"),
            "filler": ("procedure-facial-and-lip-dermal-filler",),
            "thread-types-and-selection": ("procedure-thread-lift",),
            "buccal-fat-removal-facial-fullness-assessment": ("procedure-buccal-fat-removal",),
            "acne-pigmentation-and-scars": ("biomedical-concept-acne-vulgaris",
                                             "biomedical-concept-hyperpigmentation", "biomedical-concept-scar"),
            "skin-rejuvenation": ("biomedical-concept-rejuvenation",),
        }
        for slug, topics in samples.items():
            with self.subTest(slug=slug):
                url, doc, nodes = projection(slug)
                page = url + "#webpage"
                self.assertEqual(refs(nodes[page], "specialty"), refs(self.edition[page], "specialty"))
                self.assertIn(HOME + "medical-specialty-aesthetic-medicine", refs(nodes[page], "specialty"))
                self.assertEqual(refs(nodes[url], "inLanguage"), {doc.get("lang")})
                expected = {HOME + target for target in sections.get(slug, ())}
                self.assertLessEqual(expected, refs(nodes[url], "about"))
                self.assertLessEqual(refs(nodes[url], "about"), refs(self.edition[url], "about"))
                if slug == "botox":
                    self.assertLessEqual(expected, refs(nodes[page], "about"))
                if slug == "acne-pigmentation-and-scars":
                    for service, concept in (("pigmentation", "hyperpigmentation"), ("acne-scar-evaluation", "scar")):
                        key = HOME + "procedure-" + service
                        self.assertIn(HOME + "biomedical-concept-" + concept, refs(nodes[key], "category"))
                        self.assertLessEqual(refs(nodes[key], "category"), refs(self.edition[key], "category"))
                subject = page if slug in {"thread-types-and-selection", "aesthetic-guide-en"} else url
                mentioned = refs(nodes[subject], "mentions")
                self.assertLessEqual({HOME + topic for topic in topics}, mentioned)
                self.assertLessEqual(mentioned, refs(self.edition[subject], "mentions"))
                for target in mentioned:
                    node, source = nodes[target], self.edition[target]
                    check_names(node, source, doc.get("lang"))
                    kinds = pages.types(node)
                    self.assertTrue(kinds - {"Service"}, target)
                    self.assertLessEqual(kinds, pages.types(source))
                    for prop in ("provider", "offers"):
                        values = refs(node, prop)
                        self.assertLessEqual(values, refs(source, prop))
                        if "Service" not in kinds:
                            self.assertFalse(values, target)
                if slug in {"acne-pigmentation-and-scars", "skin-rejuvenation"}:
                    links = {urljoin(url, href) for href in doc.xpath("//body//a/@href")}
                    citations = refs(nodes[url], "citation")
                    self.assertTrue(citations)
                    self.assertLessEqual(citations, links & refs(self.edition[url], "citation"))

    def test_gastric_reference_stays_educational(self):
        url, doc, nodes = projection("botox")
        check_gastric_boundary(doc, url, self.edition)
        for topic in ("topic-botox-migraine-context", "topic-botox-neurology-context"):
            node = nodes[HOME + topic]
            self.assertIn("DefinedTerm", pages.types(node))
            self.assertFalse({"provider", "offers"} & node.keys())
        for markup in (
            '<div itemscope itemtype="https://schema.org/Service"><span itemprop="name">بوتاکس معده</span></div>',
            '<div itemscope itemtype="https://schema.org/Service"><span itemprop="name">بوتاکس مِعده</span></div>',
            '<script type="application/ld+json">{"@context":"https://schema.org",'
            '"@type":"Service","description":"We offer gastric Botox."}</script>',
            '<div itemscope itemtype="https://schema.org/ServiceChannel">'
            '<link itemprop="providesService" href="/procedure-gastric-botox"></div>',
            '<script type="application/ld+json">{"@context":"https://schema.org",'
            '"@type":"Offer","name":"Gastric botox"}</script>',
            '<script type="application/ld+json">{"@context":"https://schema.org",'
            '"@id":"/procedure-gastric","provider":{"@id":"/#saeed-ghezelbash"}}</script>',
        ):
            with self.subTest(markup=markup):
                bad = deepcopy(doc)
                bad.xpath("//body")[0].append(html.fragment_fromstring(markup))
                with self.assertRaisesRegex(ValueError, "Gastric Botox"):
                    check_gastric_boundary(bad, url, self.edition)

    def test_watch_encodings_and_tracks_match_player(self):
        url, doc, nodes = projection("video-saeed-ghezelbash-subcision-technique")
        video = HOME + "video-subcision-technique"
        self.assertIn(video, refs(nodes[url + "#webpage"], "mainEntity"))
        sources = {urljoin(url, e.get("src")): e.get("type").split(";")[0]
                   for e in doc.xpath("//video//source[@src]")}
        encodings = refs(nodes[video], "encoding")
        self.assertTrue(encodings)
        self.assertEqual(encodings, refs(self.edition[video], "encoding"))
        iris = {(s, claim_edges.schema_key(p), v)
                for s, p, kind, v, _ in claim_edges.statements(doc, url) if kind == "IRI"}
        delivered = {}
        for key in encodings:
            self.assertIn("MediaObject", pages.types(nodes[key]))
            for prop in ("contentUrl", "encodingFormat", "contentSize", "bitrate", "license"):
                self.assertEqual(refs(nodes[key], prop), refs(self.edition[key], prop))
            media, = refs(nodes[key], "contentUrl")
            self.assertIn((key, "contentUrl", media), iris)
            self.assertIn((video, "encoding", key), iris)
            media_type, = refs(nodes[key], "encodingFormat")
            delivered[media] = media_type
        self.assertEqual(delivered, sources)
        tracks = doc.xpath('//video//track[@kind="captions" or @kind="subtitles"]')
        self.assertTrue(tracks)
        targets = {urljoin(url, track.attrib["src"]) for track in tracks}
        self.assertEqual(targets, refs(nodes[video], "caption"))
        self.assertEqual(targets, refs(self.edition[video], "caption"))
        for track in tracks:
            media = urljoin(url, track.attrib["src"])
            with self.subTest(media=media):
                self.assertIn((video, "caption", media), iris)
                for node in (nodes[media], self.edition[media]):
                    self.assertIn("MediaObject", pages.types(node))
                    self.assertEqual(refs(node, "encodingFormat"), {"text/vtt"})
                    self.assertEqual(refs(node, "contentUrl"), {media})
                    self.assertEqual(refs(node, "inLanguage"), {track.attrib["srclang"]})

    def test_video_caption_links_are_typed_if_present_in_microdata(self):
        url, doc, nodes = projection("video-saeed-ghezelbash-subcision-technique")
        video = HOME + "video-subcision-technique"

        def check_links(page):
            # A track's src alone is a URL. The downloadable caption is a
            # MediaObject in JSON-LD and need not be repeated in Microdata.
            for _, key, props in claim_edges.microdata_scopes(page, url):
                if key != video:
                    continue
                for prop, el in props:
                    if (claim_edges.schema_key(prop) or prop) != "caption" or not microdata.is_link(el):
                        continue
                    self.assertIn("itemscope", el.attrib, "Bare caption URL")
                    self.assertIn("https://schema.org/MediaObject", el.get("itemtype", "").split())
                    self.assertIn(microdata.value(el, url), refs(nodes[video], "caption"))

        check_links(doc)
        for media in refs(nodes[video], "caption"):
            with self.subTest(media=media):
                example = html.fragment_fromstring(
                    '<figure itemscope itemtype="https://schema.org/VideoObject">'
                    '<video><track itemprop="caption"></video></figure>')
                example.set("itemid", video)
                track = example.find(".//track")
                track.set("src", media)
                with self.assertRaisesRegex(AssertionError, "Bare caption URL"):
                    check_links(example)
                track.set("itemscope", "")
                track.set("itemtype", "https://schema.org/MediaObject")
                track.set("itemid", media)
                check_links(example)
