"""Check the physician's local bylines independently of site and breadcrumb names."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from tools import claim_edges, microdata, pages, relationships
from tools.relationships import DOCTOR, HOME, refs

DIST = Path(__file__).resolve().parents[1] / "dist"


def projection(doc, url):
    return pages.collect_nodes(pages.active_documents(doc), url)[1]


class Articles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.graph = pages.collect_nodes([json.loads((DIST / "graph.jsonld").read_bytes())], HOME)
        cls.files = {pages.ORIGIN + pages.route(f.relative_to(DIST)): f for f in DIST.rglob("*.html")}

    def check_byline(self, doc, url, named):
        article = named[url + "#article"]
        self.assertIn("Article", pages.types(article))
        self.assertEqual(doc.xpath('//head/link[@rel="canonical"]/@href'), [url])
        self.assertEqual(refs(article, "author"), {DOCTOR})
        self.assertIn(article["headline"], pages.text_view(doc)[0])
        person = named[DOCTOR]
        lang = doc.get("lang")
        self.assertEqual(article["inLanguage"], lang)
        source = self.graph[DOCTOR]
        relationships.check_names(person, source, lang)
        full, = [v for v, tag in relationships.labels(source, "name")
                 if tag == lang.lower() or tag == lang.split("-")[0]]
        self.assertEqual(doc.xpath('//head/meta[@name="author"]/@content'), [full])
        links = doc.xpath('//body//a[@rel="author" and not(ancestor-or-self::*[@hidden])]')
        self.assertEqual([(a.text_content(), pages.address(a.get("href"), url)) for a in links],
                         [(full, HOME)])
        expected = full
        if lang.split("-")[0] == "fa":
            title, expected = full.split(" ", 1)
            self.assertEqual(person["honorificPrefix"], title)
            self.assertIn(expected, refs(source, "alternateName"))
            self.assertIn(full, refs(person, "alternateName"))
        self.assertEqual(person["name"], expected)
        roles = set()
        for scope, key, props in claim_edges.microdata_scopes(doc, url):
            if key == DOCTOR:
                roles.update(scope.get("itemprop", "").split())
                self.assertEqual([microdata.value(el, url) for prop, el in props if prop == "name"],
                                 [expected])
        self.assertTrue({"author", "publisher", "reviewedBy"} <= roles)

    def test_local_bylines_including_language_controls(self):
        for url, file in self.files.items():
            doc = pages.load_page(file)
            named = projection(doc, url)
            if url + "#article" in named:
                with self.subTest(url=url):
                    self.check_byline(doc, url, named)

    def test_wrong_role_title_language_or_reviewer(self):
        url = HOME + "botox"
        doc = pages.load_page(self.files[url])
        named = projection(doc, url)
        self.check_byline(doc, url, named)
        office, = refs(named[DOCTOR], "practicesAt")
        for key, prop, wrong in (
            (DOCTOR, "honorificPrefix", []),
            (DOCTOR, "name", "محمدسعید قزلباش"),
            (DOCTOR, "name", {"@value": named[DOCTOR]["name"], "@language": "ar"}),
            (url + "#article", "author", {"@id": office}),
        ):
            with self.subTest(prop=prop, wrong=wrong):
                changed = deepcopy(named)
                changed[key][prop] = wrong
                with self.assertRaises((ValueError, AssertionError)):
                    self.check_byline(doc, url, changed)
        reviewer, = doc.xpath('//*[@itemprop="reviewedBy"]//meta[@itemprop="name"]')
        reviewer.set("content", "نام دیگر")
        with self.assertRaises(AssertionError):
            self.check_byline(doc, url, named)

    def test_coauthor_change_is_protected(self):
        url = HOME + "saeed-ghezelbash-research-education-and-clinical-decisions"
        doc = pages.load_page(self.files[url])
        old = claim_edges.project(doc, url)[1]
        author = next(json.loads(v)[0] for _, _, p, v in old if p == "author.name")
        script = next(s for s in doc.xpath('//script[@type="application/ld+json"]') if author in s.text)
        script.text = script.text.replace(json.dumps(author, ensure_ascii=False), '"Other author"', 1)
        self.assertTrue(old - claim_edges.project(doc, url)[1])

    def check_social(self, doc, url):
        article = projection(doc, url).get(url + "#article")
        actual = [(m.get("property"), m.get("content")) for m in
                  doc.xpath('//head/meta[starts-with(@property,"article:")]')]
        if not article:
            self.assertEqual(actual, [])
            return
        self.assertEqual(refs(article, "author"), {DOCTOR})
        self.assertEqual(doc.xpath('//head/meta[@property="og:type"]/@content'), ["article"])
        prefix = doc.get("prefix", "").split()
        self.assertEqual([prefix[i + 1] for i, key in enumerate(prefix[:-1]) if key == "article:"],
                         ["https://ogp.me/ns/article#"])
        modified = article["dateModified"]
        self.assertEqual(doc.xpath('//body//time[@itemprop="dateModified"]/@datetime'), [modified])
        self.assertEqual(actual, [("article:author", HOME), ("article:modified_time", modified)])

    def test_social_by_subject_and_visible_date(self):
        profile = pages.load_page(self.files[HOME])
        self.assertEqual(profile.xpath('//head/meta[@property="og:type"]/@content'), ["profile"])
        self.assertEqual(refs(projection(profile, HOME)[DOCTOR], "url"), {HOME})
        for url, file in self.files.items():
            with self.subTest(url=url):
                self.check_social(pages.load_page(file), url)

    def test_social_rejects_stale_missing_duplicate_and_wrong_namespace(self):
        url = HOME + "botox"
        doc = pages.load_page(self.files[url])
        self.check_social(doc, url)
        for fault in ("missing", "duplicate", "stale", "namespace", "fragment"):
            bad = deepcopy(doc)
            author, = bad.xpath('//head/meta[@property="article:author"]')
            modified, = bad.xpath('//head/meta[@property="article:modified_time"]')
            if fault == "missing":
                author.drop_tree()
            elif fault == "duplicate":
                author.addnext(deepcopy(author))
            elif fault == "stale":
                modified.set("content", "2000-01-01")
            elif fault == "namespace":
                bad.set("prefix", bad.get("prefix").replace("/article#", "/profile#"))
            else:
                author.set("content", DOCTOR)
            with self.subTest(fault=fault), self.assertRaises(AssertionError):
                self.check_social(bad, url)
