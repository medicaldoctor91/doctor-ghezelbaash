"""Check the physician's local bylines independently of site and breadcrumb names."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from tests.article_metadata import ARTICLE_NS, article_dates, check_article_meta
from tools import claim_edges, microdata, pages, relationships
from tools.relationships import DOCTOR, HOME, refs

DIST = Path(__file__).resolve().parents[1] / "dist"


def projection(doc, url):
    return pages.collect_nodes(pages.active_documents(doc), url)[1]


class Articles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.graph = pages.collect_nodes([json.loads((DIST / "graph.jsonld").read_bytes())], HOME)
        cls.dates = article_dates(cls.graph)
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
        language = lang.split("-")[0]
        if language in {"fa", "ar", "ckb"}:
            title, expected = full.split(" ", 1)
            self.assertEqual(title, {"fa": "دکتر", "ar": "الدكتور", "ckb": "دکتۆر"}[language])
            self.assertIn(person["honorificPrefix"], (title, {"@value": title}))
            self.assertIn(expected, refs(source, "alternateName"))
            self.assertIn(full, refs(person, "alternateName"))
        elif language == "en":
            self.assertEqual(person["honorificPrefix"], "Dr.")
        self.assertEqual(person["name"], expected)
        roles = set()
        for scope, key, props in claim_edges.microdata_scopes(doc, url):
            if key == DOCTOR:
                props = list(props)
                roles.update(scope.get("itemprop", "").split())
                self.assertEqual([microdata.value(el, url) for prop, el in props if prop == "name"],
                                 [expected])
                if language in {"ar", "ckb"}:
                    self.assertEqual([microdata.value(el, url) for prop, el in props
                                      if prop == "honorificPrefix"], [title])
        self.assertTrue({"author", "publisher", "reviewedBy"} <= roles)

    def test_iraqi_guide_names_stay_bound_to_their_own_language(self):
        for code, prefix, name in (("ar-IQ", "الدكتور", "سعيد قزلباش"),
                                   ("ckb-IQ", "دکتۆر", "سەعید قزلباش")):
            url = HOME + "aesthetic-guide-" + code.lower()
            doc = pages.load_page(self.files[url])
            named = projection(doc, url)
            self.check_byline(doc, url, named)
            person = named[DOCTOR]
            self.assertEqual(person["name"], name)
            self.assertIn(prefix + " " + name, refs(self.graph[DOCTOR], "alternateName"))
            for key, bad in (("name", prefix + " " + name), ("name", "سعید قزلباش"),
                             ("honorificPrefix", "Dr."), ("alternateName", [])):
                with self.subTest(lang=code, key=key, bad=bad):
                    changed = deepcopy(named)
                    changed[DOCTOR][key] = bad
                    with self.assertRaises((ValueError, AssertionError)):
                        self.check_byline(doc, url, changed)
            for field, value in (("honorificPrefix", prefix), ("alternateName", name)):
                source = deepcopy(self.graph[DOCTOR])
                source[field] = [item for item in source[field]
                                 if (item.get("@value") if isinstance(item, dict) else item) != value]
                with self.assertRaises(ValueError):
                    relationships.check_names(person, source, code)
            reviewer, = doc.xpath('//*[@itemprop="reviewedBy"]//meta[@itemprop="honorificPrefix"]')
            reviewer.set("content", "Dr.")
            with self.assertRaises(AssertionError):
                self.check_byline(doc, url, named)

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
        for title in ("دکتر", {"@value": "دکتر"}):
            equivalent = deepcopy(named)
            equivalent[DOCTOR]["honorificPrefix"] = title
            self.check_byline(doc, url, equivalent)
        office, = refs(named[DOCTOR], "practicesAt")
        for key, prop, wrong in (
            (DOCTOR, "honorificPrefix", []),
            (DOCTOR, "honorificPrefix", {"@value": "استاد"}),
            (DOCTOR, "honorificPrefix", {"@value": "دکتر", "@language": "ar"}),
            (DOCTOR, "honorificPrefix", {"@value": "دکتر", "@type": "xsd:date"}),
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
        check_article_meta(doc, url, self.dates)
        self.assertEqual(article is not None, url in self.dates, url)
        if article:
            self.assertEqual(refs(article, "author"), {DOCTOR})
            self.assertEqual(article["dateModified"], self.dates[url])
            self.assertEqual(doc.xpath('//body//time[@itemprop="dateModified"]/@datetime'),
                             [self.dates[url]])

    def test_social_by_subject_and_visible_date(self):
        profile = pages.load_page(self.files[HOME])
        self.assertEqual(profile.xpath('//head/meta[@property="og:type"]/@content'), ["profile"])
        self.assertEqual(refs(projection(profile, HOME)[DOCTOR], "url"), {HOME})
        for url, file in self.files.items():
            with self.subTest(url=url):
                self.check_social(pages.load_page(file), url)

    def test_scoped_article_properties(self):
        url = HOME + "botox"
        doc = pages.load_page(self.files[url])
        head = doc.find("head")
        author, = head.xpath('./meta[@property="article:author"]')
        modified, = head.xpath('./meta[@property="article:modified_time"]')
        modified.addnext(author)
        self.check_social(doc, url)
        for node in (head, author, modified):
            with self.subTest(scope=node.tag, prop=node.get("property")):
                node.set("prefix", "article: " + ARTICLE_NS)
                self.check_social(doc, url)
                node.set("prefix", "article: https://ogp.me/ns/profile#")
                with self.assertRaisesRegex(ValueError, "wrong effective namespace"):
                    self.check_social(doc, url)
                del node.attrib["prefix"]
        home = pages.load_page(self.files[HOME])
        author.set("prefix", "article: " + ARTICLE_NS)
        home.find("head").append(author)
        with self.assertRaisesRegex(ValueError, "differs from edition"):
            self.check_social(home, HOME)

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
            with self.subTest(fault=fault), self.assertRaisesRegex(ValueError, "namespace|differs from edition"):
                self.check_social(bad, url)
