"""Protect visible selection questions, landing sections and answer attribution."""
from collections import defaultdict
from copy import deepcopy
import json
from pathlib import Path
import unittest
from urllib.parse import urldefrag, urljoin
from rdflib import URIRef

from tests.inline_resources import inline_resources
from tools import microdata, pages
from tools.relationships import DOCTOR, HOME, refs
from tools.semantic import SC, local_jsonld

DIST = Path(__file__).resolve().parents[1] / "dist"
CITY = HOME + "city-kermanshah"

# Clinical distinctions for the new excerpts, independent of the approved edition.
# A matching pair of projections can still repeat the same incorrect topic.
EDITORIAL_TOPICS = {
    "botox-doctor-selection-criteria": {"procedure-botulinum-toxin-aesthetic-treatment"},
    "filler-doctor-selection-criteria": {"procedure-facial-and-lip-dermal-filler"},
    "thread-lift-doctor-selection-criteria": {"procedure-thread-lift"},
    "jalupro-profhilo-skin-booster-doctor-selection-criteria": {"procedure-injectable-skin-booster"},
    "prp-skin-doctor-selection-criteria": {"procedure-platelet-rich-plasma-skin-treatment"},
    "acne-pigmentation-scar-doctor-selection-criteria": {
        "biomedical-concept-acne-vulgaris", "biomedical-concept-hyperpigmentation", "biomedical-concept-scar"
    },
}

# Article, clinical subject and source headings. A direct link opens the same
# passage in the focused article, including when loaded from the deferred guide.
SERVICE_SECTIONS = {
    "botox": ("botox", (
        "iranian-vs-imported-botox-products", "natural-botox-and-preserved-facial-movement",
        "long-term-botox-response-and-resistance")),
    "upper-face-botox": ("botox", ("forehead-lines-overactivity-vs-compensation",)),
    "filler": ("filler", (
        "filler-selection-by-indication-and-tissue", "filler-brand-authenticity",
        "permanent-filler-risks", "filler-longevity")),
    "filler-material-selection-and-tissue-behavior": ("filler", (
        "non-hyaluronic-acid-filler-and-hyaluronidase-limitations",)),
    "facial-filler-by-anatomic-area-and-cause": ("filler", (
        "lip-filler-effects-on-shape-volume-and-proportion", "cheek-filler-effects",
        "tear-trough-filler-candidacy")),
    "thread-lift": ("thread-lift", (
        "silhouette-thread-lift-results", "thread-lift-thin-face-candidacy",
        "thread-lift-for-severe-laxity-limitations")),
    "thread-types-and-selection": ("thread-lift", (
        "thread-material-properties", "thread-brand-vs-clinical-selection",
        "cog-thread-lifting-strength", "cone-threads-vs-cog-threads")),
}
DIRECT_LINKS = {
    "iranian-vs-imported-botox-products", "natural-botox-and-preserved-facial-movement",
    "forehead-lines-overactivity-vs-compensation", "filler-selection-by-indication-and-tissue",
    "filler-brand-authenticity", "non-hyaluronic-acid-filler-and-hyaluronidase-limitations",
    "lip-filler-effects-on-shape-volume-and-proportion", "silhouette-thread-lift-results",
    "thread-lift-for-severe-laxity-limitations", "thread-material-properties",
    "thread-brand-vs-clinical-selection",
}


def edges(doc, url):
    ids = {e.get("id"): e for e in doc.xpath("//*[@id]")}
    result = defaultdict(set)
    if url == HOME and not doc.xpath('//*[@itemscope]'):
        # The home profile's supported representation is active JSON-LD. Read
        # its RDF, not only structural JSON strings: a sameAs literal must not
        # be mistaken for an identity IRI when a context coercion is lost.
        for data in pages.active_documents(doc):
            graph = local_jsonld(json.dumps(data), url)
            for subject, predicate, value in graph:
                if not str(predicate).startswith(str(SC)):
                    continue
                if predicate == SC.sameAs and not isinstance(value, URIRef):
                    continue
                result[str(subject), str(predicate).removeprefix(str(SC))].add(str(value))
        return result
    for scope in doc.xpath("//*[@itemscope and @itemid]"):
        subject = urljoin(url, scope.get("itemid"))
        for key, element in microdata.properties(scope, ids):
            result[subject, key].add(microdata.value(element, url))
    # A topic may also be an explicit, independently checked RDFa link
    # inside its own scope. Author and answer links remain mandatory in MD.
    if doc.xpath('//*[@property="https://schema.org/about"]'):
        for subject, key, target in inline_resources(doc, url):
            if key == "about":
                result[subject, key].add(target)
    return result


class AnswerAttribution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.edition = pages.collect_nodes([json.loads((DIST / "graph.jsonld").read_bytes())], HOME)
        cls.expected = defaultdict(dict)
        for key, node in cls.edition.items():
            if "Question" in pages.types(node):
                for location in refs(node, "url"):
                    cls.expected[urldefrag(location).url][key] = refs(node, "acceptedAnswer")

    def check_pair(self, question, answer, named, graph):
        self.assertIn("Question", pages.types(named[question]))
        self.assertIn("Answer", pages.types(named[answer]))
        self.assertEqual(refs(named[question], "acceptedAnswer"), {answer})
        self.assertEqual(graph[question, "acceptedAnswer"], {answer})
        for subject in (question, answer):
            topics = refs(named[subject], "about")
            self.assertTrue(topics, subject)
            self.assertFalse(topics - named.keys(), subject)
            if subject in self.edition:
                # A multilingual answer may cover more topics than its question.
                self.assertEqual(topics, refs(self.edition[subject], "about"), subject)
            self.assertEqual(graph[subject, "about"], topics, subject)
        self.assertEqual(refs(named[answer], "author"), {DOCTOR})
        self.assertEqual(graph[answer, "author"], {DOCTOR})

    def check_selection(self, heading, url, named, graph, service=None):
        text = pages.compact(heading.text_content())
        anchor = url + "#" + heading.get("id")
        found = [key for key, node in named.items() if "Question" in pages.types(node)
                 and anchor in refs(node, "url") and pages.compact(node["name"]) == text]
        self.assertEqual(len(found), 1, anchor)
        question = found[0]
        answer, = refs(named[question], "acceptedAnswer")
        self.check_pair(question, answer, named, graph)
        if "کرمانشاه" in text:
            self.assertIn("City", pages.types(named[CITY]))
            for subject in (question, answer):
                self.assertEqual(refs(named[subject], "spatialCoverage"), {CITY})
                self.assertEqual(graph[subject, "spatialCoverage"], {CITY})
        if service or (heading.get("id") in EDITORIAL_TOPICS and question not in self.edition):
            # Editorial excerpts have an author, but cannot reuse an attested answer.
            self.assertNotIn(question, self.edition)
            self.assertNotIn(answer, self.edition)
            # Comments do not form a visible paragraph. Keep checking the first element.
            source = next(heading.itersiblings(tag="*"), None)
            self.assertIsNotNone(source)
            self.assertEqual(source.tag, "p")
            self.assertTrue(source.get("id"))
            self.assertEqual(pages.compact(named[answer]["text"]), pages.compact(source.text_content()))
            self.assertIn(url + "#" + source.get("id"), refs(named[answer], "url"))
            topic_key = service + "-doctor-selection-criteria" if service else heading.get("id")
            required = {HOME + name for name in EDITORIAL_TOPICS[topic_key]}
            if service:
                topic, = required
                self.assertEqual(refs(named[topic], "provider"), {DOCTOR})
                self.assertEqual(refs(named[topic], "url"), {HOME + service})
                self.assertEqual(graph[question, "url"], {anchor})
                self.assertEqual(graph[answer, "url"], {url + "#" + source.get("id")})
                self.assertEqual(graph[answer, "parentItem"], {question})
                self.assertEqual(refs(named[answer], "parentItem"), {question})
                self.assertEqual(graph[answer, "text"], {source.text_content()})
                for parent in (url + "#webpage", url + "#article"):
                    self.assertIn(parent, refs(named[question], "isPartOf"))
                    self.assertIn(question, refs(named[parent], "hasPart"))
                self.assertIn(question, graph[url + "#webpage", "hasPart"])
            for subject in (question, answer):
                self.assertEqual(refs(named[subject], "about"), required)
                for prop in ("reviewedBy", "lastReviewed", "reviewedAt", "annotationReviewStatus"):
                    self.assertFalse(refs(named[subject], prop), subject)
                    self.assertFalse(graph[subject, prop], subject)

    def test_service_answers_and_guide_links(self):
        home = pages.load_page(DIST / "index.html")
        linked = set()
        for slug, (service, headings) in SERVICE_SECTIONS.items():
            url = HOME + slug
            doc = pages.load_page(DIST / (slug + ".html"))
            _, named = pages.collect_nodes(pages.active_documents(doc), url)
            graph = edges(doc, url)
            for key in headings:
                with self.subTest(url=url, section=key):
                    heading = doc.get_element_by_id(key)
                    self.check_selection(heading, url, named, graph, service)
                    if key in DIRECT_LINKS:
                        start = home.get_element_by_id(key)
                        self.assertEqual(start.text_content(), heading.text_content())
                        self.assertIn(url + "#" + key,
                                      {urljoin(HOME, href) for href in start.xpath(".//a/@href")})
                        linked.add(key)
        self.assertEqual(linked, DIRECT_LINKS)

    def test_selection_previews_match(self):
        for slug in ("botox", "botox-pre-injection-clinical-assessment",
                     "botox-for-jaw-neck-body-and-hyperhidrosis", "filler",
                     "filler-material-selection-and-tissue-behavior", "thread-lift",
                     "thread-types-and-selection"):
            with self.subTest(slug=slug):
                doc = pages.load_page(DIST / (slug + ".html"))
                title, = doc.xpath("//head/title/text()")
                description, = doc.xpath('//head/meta[@name="description"]/@content')
                self.assertIn("دکتر سعید قزلباش", title)
                for key, value in (("title", title), ("description", description)):
                    self.assertEqual(doc.xpath('//head/meta[@property=$p]/@content', p="og:" + key), [value])
                    self.assertEqual(doc.xpath('//head/meta[@name=$n]/@content', n="twitter:" + key), [value])

    def test_published_pages(self):
        public = pages.sitemap(DIST)
        checked = set()
        for path in DIST.rglob("*.html"):
            url = pages.ORIGIN + pages.route(path.relative_to(DIST))
            if url == HOME or url not in public:
                continue
            doc = pages.load_page(path)
            headings = [h for h in doc.xpath("//article//*[self::h2 or self::h3 or self::h4]")
                        if h.text_content().strip().startswith(("بهترین دکتر", "بهترین پزشک"))
                        and h.text_content().strip().endswith("؟")]
            if url not in self.expected and not headings:
                continue
            _, named = pages.collect_nodes(pages.active_documents(doc), url)
            graph = edges(doc, url)
            for question, answers in self.expected.get(url, {}).items():
                with self.subTest(question=question):
                    self.assertEqual(len(answers), 1)
                    self.check_pair(question, next(iter(answers)), named, graph)
            for heading in headings:
                with self.subTest(url=url, heading=heading.get("id")):
                    self.check_selection(heading, url, named, graph)
            checked.add(url)
        self.assertFalse(self.expected.keys() - checked)

    def test_matched_but_incorrect_topics_and_missing_metadata(self):
        url = HOME + "botox"
        doc = pages.load_page(DIST / "botox.html")
        _, named = pages.collect_nodes(pages.active_documents(doc), url)
        graph = edges(doc, url)
        for suffix, prop in [("-kermanshah", "about"), ("-kermanshah", "spatialCoverage"),
                             ("", "author"), ("", "reviewedBy")]:
            heading = doc.get_element_by_id("botox-doctor-selection-criteria" + suffix)
            self.check_selection(heading, url, named, graph)
            nodes, props = deepcopy(named), deepcopy(graph)
            question = nodes[url + "#question-" + heading.get("id")]
            answer, = refs(question, "acceptedAnswer")
            if prop in ("about", "reviewedBy"):
                # Agreement between the two syntaxes cannot legitimize a false claim.
                nodes[answer][prop] = {"@id": DOCTOR}
                props[answer, prop] = {DOCTOR}
            else:
                props.pop((answer, prop))
            with self.subTest(prop=prop), self.assertRaises(AssertionError):
                self.check_selection(heading, url, nodes, props)

    def check_home_identity(self, home):
        _, named = pages.collect_nodes(pages.active_documents(home), HOME)
        profiles = {self.edition[HOME + "evidence-paziresh24"]["url"],
                    "https://nobatai.ir/doctors/dr-mohammad-saeed-ghazlbash"}
        office = HOME + "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah"
        for nodes in (named, self.edition):
            self.assertIn(DOCTOR, nodes)
            self.assertIn(office, nodes)
            self.assertTrue(profiles <= refs(nodes[DOCTOR], "sameAs"))
            self.assertFalse(profiles & refs(nodes[office], "sameAs"))
        self.assertTrue(profiles <= edges(home, HOME)[DOCTOR, "sameAs"])

    def test_selection_links_and_identity(self):
        home = pages.load_page(DIST / "index.html")
        self.check_home_identity(home)
        for slug in ("botox", "filler", "thread-lift"):
            article = pages.load_page(DIST / (slug + ".html"))
            for suffix in ("", "-kermanshah"):
                fragment = slug + "-doctor-selection-criteria" + suffix
                start = home.get_element_by_id(fragment)
                target = article.get_element_by_id(fragment)
                self.assertEqual(pages.compact(start.text_content()), pages.compact(target.text_content()))
                self.assertIn(HOME + slug + "#" + fragment,
                              {urljoin(HOME, href) for href in start.xpath(".//a/@href")})

    def test_home_identity_adapter_rejects_missing_data_and_literal_links(self):
        home = pages.load_page(DIST / "index.html")
        self.check_home_identity(home)
        self.assertFalse(edges(home, HOME + 'article')[DOCTOR, 'sameAs'])
        missing = deepcopy(home)
        for script in missing.xpath('//script[@type="application/ld+json"]'):
            script.getparent().remove(script)
        with self.assertRaises(AssertionError):
            self.check_home_identity(missing)
        bad = deepcopy(home)
        script, = bad.xpath('//script[@type="application/ld+json"]')
        data = json.loads(script.text)
        data['@context']['sameAs'].pop('@type')
        script.text = json.dumps(data)
        # The JSON strings and visible links still exist. Their loss of RDF
        # identity semantics must nevertheless fail the home attribution check.
        with self.assertRaises(AssertionError):
            self.check_home_identity(bad)

    def test_home_identity_adapter_rejects_misattribution_to_the_office(self):
        home = pages.load_page(DIST / 'index.html')
        script, = home.xpath('//script[@type="application/ld+json"]')
        data = json.loads(script.text)
        nodes = pages.collect_nodes([data], HOME)[1]
        office = HOME + 'dr-saeed-ghezelbash-aesthetic-clinic-kermanshah'
        nodes[office]['sameAs'].append('https://nobatai.ir/doctors/dr-mohammad-saeed-ghazlbash')
        data['@graph'] = list(nodes.values())
        script.text = json.dumps(data)
        with self.assertRaises(AssertionError):
            self.check_home_identity(home)
