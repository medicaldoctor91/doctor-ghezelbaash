"""Page-specific identity and reciprocal navigation in the delivered site."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from urllib.parse import urljoin
from rdflib import Graph, Literal, URIRef

from tools import claim_edges, microdata, pages, semantic
from tools.relationships import DOCTOR, HOME, refs

ROOT = Path(__file__).resolve().parents[1] / "dist"


class ProfileDelivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main = semantic.turtle(ROOT, "graph.ttl")
        cls.body = (ROOT / "index.html").read_text(encoding="utf-8")
        cls.doc = pages.load_page(ROOT / "index.html")
        cls.data, = pages.active_documents(cls.doc)
        cls.by_id = pages.collect_nodes([cls.data], HOME)[1]
        cls.homepage, = refs(cls.by_id[DOCTOR], "mainEntityOfPage")

    def test_exact_edition_and_supported_profile(self):
        full = semantic.jsonld(ROOT, "graph.compact.jsonld")
        self.assertTrue(semantic.isomorphic(self.main, full))
        profile, _ = semantic.check_profile(self.main, self.body)
        self.assertTrue((semantic.DOC, semantic.SC.practicesAt, None) in profile)
        self.assertFalse(any(profile.subjects(semantic.RDF.type, semantic.SC.BreadcrumbList)))
        self.assertTrue(self.doc.xpath('//head/link[@rel="describedby" and @href="/graph.compact.jsonld"]'))
        self.assertTrue(self.doc.xpath('//body//a[@href="/graph.jsonld"]'))

    def test_anonymous_catalog_rows_match_the_edition_exactly(self):
        sc = semantic.SC
        profile, _ = semantic.check_profile(self.main, self.body)
        verified = semantic.verified_catalog_rows(profile, self.main)
        entries = list(verified.subjects(semantic.RDF.type, sc.ListItem))
        root, = profile.objects(semantic.DOC, sc.hasOfferCatalog)
        self.assertTrue(entries)
        row = entries[0]
        group, = verified.subjects(sc.itemListElement, row)
        other = next(g for g in profile.objects(root, sc.itemListElement) if g != group)
        item, = profile.objects(row, sc.item)
        visit = semantic.SITE["aesthetic-medical-consultation-offer"]
        changes = {
            "missing member": lambda g: g.remove((group, sc.itemListElement, row)),
            "wrong position": lambda g: g.set((row, sc.position, Literal(-1))),
            "substituted offer": lambda g: g.set((row, sc.item, visit)),
            "two offers": lambda g: g.add((row, sc.item, visit)),
            "moved row": lambda g: (g.remove((group, sc.itemListElement, row)),
                                    g.add((other, sc.itemListElement, row))),
            "shared member": lambda g: g.add((other, sc.itemListElement, row)),
            "extra fact": lambda g: g.add((row, sc.name, Literal("unverified"))),
            "different type": lambda g: g.set((row, semantic.RDF.type, sc.Person)),
            "wrong physician": lambda g: g.remove((item, sc.offeredBy, semantic.DOC)),
            "wrong incoming relation": lambda g: g.add((semantic.DOC, sc.author, row)),
        }
        for label, mutate in changes.items():
            with self.subTest(label=label):
                corrupted = Graph()
                corrupted += profile
                mutate(corrupted)
                with self.assertRaises(ValueError):
                    semantic.verified_catalog_rows(corrupted, self.main)

    def test_biography_cites_the_papers_with_their_own_headlines_and_authors(self):
        # Select the works from the edition, not from the page under test.
        _, edition = pages.collect_nodes([json.loads((ROOT / "graph.jsonld").read_bytes())], HOME)
        papers = {HOME + "article-omega-3-bipolar-i-2016",
                  HOME + "article-mdd-attachment-dissociation-trauma-2021"}
        path = ROOT / "saeed-ghezelbash-research-education-and-clinical-decisions.html"
        url = HOME + path.stem
        doc = pages.load_page(path)
        _, nodes = pages.collect_nodes(pages.active_documents(doc), url)
        profile, = [node for node in nodes.values() if "ProfilePage" in pages.types(node)
                    and url in refs(node, "url")]
        self.assertEqual(refs(profile, "mainEntity"), {DOCTOR})
        self.assertLessEqual(papers, refs(profile, "citation"))
        triples = list(claim_edges.statements(doc, url))
        links = {urljoin(url, href) for href in doc.xpath("//body//a/@href")}
        for key in papers:
            with self.subTest(paper=key):
                source, paper = edition[key], nodes[key]
                self.assertIn("ScholarlyArticle", pages.types(paper))
                self.assertEqual(refs(paper, "url"), refs(source, "url"))
                self.assertTrue(links & (refs(source, "url") | refs(source, "sameAs")))
                self.assertEqual(paper["author"], source["author"])
                self.assertIn({"@id": DOCTOR}, paper["author"])
                title, = refs(source, "headline")
                self.assertEqual(refs(paper, "name"), {title})
                headlines = {(kind, value) for subject, predicate, kind, _, value in triples
                             if subject == key and claim_edges.schema_key(predicate) == "headline"}
                self.assertEqual(headlines, {("literal", title)})

    def test_false_or_missing_identity_and_misattribution(self):
        def changed(mutator):
            payload = deepcopy(self.data)
            nodes = pages.collect_nodes([payload], HOME)[1]
            payload["@graph"] = list(nodes.values())
            mutator(nodes)
            tag = '<script type="application/ld+json">' + json.dumps(payload) + '</script>'
            with self.assertRaises(ValueError):
                semantic.check_profile(self.main, '<head>' + tag + '</head>')

        office, = refs(self.by_id[DOCTOR], "practicesAt")
        paper = next(i for i, n in self.by_id.items() if "ScholarlyArticle" in pages.types(n))
        changed(lambda g: g[DOCTOR].pop("owns"))
        changed(lambda g: g[office].pop("owner"))
        changed(lambda g: g[office].update(sameAs="https://example.org/not-the-practice"))
        changed(lambda g: g[paper].update(author={"@id": DOCTOR}))
        changed(lambda g: g[self.homepage].update(mainEntity={"@id": office}))

    def test_reader_preserves_the_profile_without_requiring_an_inline_archive(self):
        payload = deepcopy(self.data)
        payload["@graph"] = list(pages.collect_nodes([payload], HOME)[1].values())
        entry = {"document": payload}
        meta = {"schemaVersion": 3, "scripts": [entry]}
        pages.check_reader_metadata(self.doc, meta)
        for node in entry["document"]["@graph"]:
            if node["@id"] == DOCTOR:
                node.pop("practicesAt")
        with self.assertRaisesRegex(ValueError, "stale Reader"):
            pages.check_reader_metadata(self.doc, meta)
        meta["scripts"] = []
        with self.assertRaisesRegex(ValueError, "Reader home subject"):
            pages.check_reader_metadata(self.doc, meta)

    def assert_prior_claims(self, profile):
        # Exact language/datatype-qualified RDF is checked by check_profile.
        # This separate historical fixture protects every identity and lexical
        # claim of the removed Microdata, not a count of nodes or HTML attributes.
        fixture = json.loads((ROOT.parent / "tests/fixtures/home_profile_claims.json").read_text())
        for claim in fixture["claims"]:
            subject, predicate = URIRef(claim["subject"]), URIRef(claim["predicate"])
            kind = URIRef if claim["kind"] == "iri" else Literal
            self.assertTrue(any(isinstance(value, kind) and str(value) == claim["value"]
                                for value in profile.objects(subject, predicate)), claim)

    def test_prior_microdata_claims_survive_without_the_redundant_format(self):
        profile, _ = semantic.check_profile(self.main, self.body)
        self.assert_prior_claims(profile)
        profile.remove((semantic.DOC, semantic.SC.telephone, None))
        with self.assertRaises(AssertionError):
            self.assert_prior_claims(profile)

    def test_home_without_microdata_still_requires_the_complete_profile(self):
        self.assertFalse(self.doc.xpath('//*[@itemscope or @itemprop or @itemtype or @itemid or @itemref]'))
        self.assertEqual(microdata.check(self.doc, HOME, self.by_id, scientific=self.main), (0, 0))
        with self.assertRaisesRegex(ValueError, "Missing page Microdata"):
            microdata.check(self.doc, HOME, self.by_id)
        with self.assertRaisesRegex(ValueError, "Missing page Microdata"):
            microdata.check(self.doc, HOME + "article", self.by_id, scientific=self.main)
        empty = deepcopy(self.doc)
        for script in empty.xpath('//script[@type="application/ld+json"]'):
            script.getparent().remove(script)
        with self.assertRaisesRegex(ValueError, "active profile"):
            microdata.check(empty, HOME, {}, scientific=self.main)
        for key, field in ((DOCTOR, "identifier"), (self.homepage, "mainEntity"),
                           (next(iter(refs(self.by_id[DOCTOR], "practicesAt"))), "owner")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                payload = deepcopy(self.data)
                nodes = pages.collect_nodes([payload], HOME)[1]
                nodes[key].pop(field)
                payload["@graph"] = list(nodes.values())
                changed = deepcopy(self.doc)
                changed.xpath('//script[@type="application/ld+json"]')[0].text = json.dumps(payload)
                microdata.check(changed, HOME, nodes, scientific=self.main)

    def test_all_documented_direct_downloads_are_required_and_can_grow(self):
        payload = deepcopy(self.data)
        nodes = pages.collect_nodes([payload], HOME)[1]
        dataset = nodes[pages.DATASET]
        payload["@graph"] = list(nodes.values())
        dataset["distribution"].pop()
        tag = lambda: '<head><script type="application/ld+json">' + json.dumps(payload) + '</script></head>'
        with self.assertRaisesRegex(ValueError, "direct Dataset downloads"):
            semantic.check_profile(self.main, tag())

        payload = deepcopy(self.data)
        nodes = pages.collect_nodes([payload], HOME)[1]
        payload["@graph"] = list(nodes.values())
        uri = HOME + 'additional-documented-download'
        target = HOME + 'additional-data.json'
        nodes[pages.DATASET]['distribution'].append({'@id': uri})
        payload['@graph'].append({'@id': uri, '@type': 'DataDownload',
                                 'contentUrl': target, 'encodingFormat': 'application/json'})
        edition = Graph() + self.main
        edition.add((URIRef(pages.DATASET), semantic.SC.distribution, URIRef(uri)))
        edition.add((URIRef(uri), semantic.RDF.type, semantic.SC.DataDownload))
        edition.add((URIRef(uri), semantic.SC.contentUrl, URIRef(target)))
        edition.add((URIRef(uri), semantic.SC.encodingFormat, Literal('application/json')))
        semantic.check_profile(edition, tag())

    def test_dataset_card_does_not_replace_the_linked_corpus(self):
        self.assertFalse(list(pages.corpus_documents([self.data])))
        full = json.loads((ROOT / 'graph.compact.jsonld').read_text())
        self.assertEqual(len(list(pages.corpus_documents([full]))), 1)

    def test_direct_media_links_keep_original_identity_and_creator_attribution(self):
        profile, _ = semantic.check_profile(self.main, self.body)
        images = [key for key, node in self.by_id.items()
                  if 'ImageObject' in pages.types(node) and node.get('@reverse')]
        self.assertTrue(images)

        def changed(mutator, message):
            payload = deepcopy(self.data)
            nodes = pages.collect_nodes([payload], HOME)[1]
            payload['@graph'] = list(nodes.values())
            mutator(nodes)
            tag = '<head><script type="application/ld+json">' + json.dumps(payload) + '</script></head>'
            with self.assertRaisesRegex(ValueError, message):
                semantic.check_profile(self.main, tag)

        image = images[0]
        changed(lambda g:g[image].pop('@reverse'), 'Missing named image relationship')
        changed(lambda g:g[image].pop('contentUrl'), 'Incomplete image attribution')
        changed(lambda g:g[image].update(url=HOME+'media/incorrect.jpg'), 'Unsupported profile claim')
        changed(lambda g:g[image].update(creator=DOCTOR), 'Creator must resolve to a typed object')
        changed(lambda g:g[pages.DATASET].update(creator=DOCTOR), 'Creator must resolve to a typed object')

    def test_media_shortcuts_follow_only_the_source_backed_image_and_owner(self):
        graph = Graph()
        image, url = URIRef(HOME+'new-documented-image'), URIRef(HOME+'media/new-image.jpg')
        unrelated = URIRef(HOME+'unrelated-person')
        for triple in [(image,semantic.RDF.type,semantic.SC.ImageObject),
                       (image,semantic.SC.creator,semantic.DOC),
                       (image,semantic.SC.contentUrl,url),
                       (semantic.DOC,semantic.SC.image,image),
                       (unrelated,semantic.SC.image,image)]:
            graph.add(triple)
        links = set(semantic.profile_links(graph))
        self.assertIn((image,semantic.SC.url,url),links)
        self.assertIn((semantic.DOC,semantic.SC.image,url),links)
        self.assertNotIn((unrelated,semantic.SC.image,url),links)
        graph.remove((image,semantic.SC.creator,semantic.DOC))
        self.assertNotIn((image,semantic.SC.url,url),set(semantic.profile_links(graph)))

    def test_topic_hierarchy_reaches_the_same_author_in_both_formats(self):
        public = pages.sitemap(ROOT)
        profile = self.by_id[self.homepage]
        for f in ROOT.rglob("*.html"):
            url = pages.ORIGIN + pages.route(f.relative_to(ROOT))
            if url == HOME or url not in public:
                continue
            doc = pages.load_page(f)
            _, named = pages.collect_nodes(pages.active_documents(doc), url)
            roots = [n for n in named.values() if url in refs(n, "url") and
                     any(t.endswith("Page") for t in pages.types(n))]
            for page in roots:
                key = page["@id"]
                if DOCTOR not in refs(page, "author") or self.homepage not in refs(page, "isPartOf"):
                    continue
                with self.subTest(page=url):
                    self.assertIn(key, refs(profile, "hasPart"))
                    self.assertIn(DOCTOR, refs(self.by_id[key], "author"))
                    self.assertIn(self.homepage, refs(self.by_id[key], "isPartOf"))
                    byline = doc.xpath('//article//a[@rel="author" and not(ancestor::a)]')
                    self.assertTrue(any(urljoin(url, a.get("href")) == HOME and a.text_content().strip()
                                        for a in byline))
                    scopes = doc.xpath('//*[@itemid=$key and not(@itemprop)]', key=key)
                    ids = {e.get("id"): e for e in doc.xpath("//*[@id]")}
                    edges = {(k, microdata.value(e, url)) for scope in scopes
                             for k, e in microdata.properties(scope, ids)}
                    for edge, reverse in (("hasPart", "isPartOf"), ("isPartOf", "hasPart")):
                        for peer in refs(page, edge) - {self.homepage}:
                            target = named.get(peer, {})
                            if not any(t.endswith("Page") for t in pages.types(target)):
                                continue
                            self.assertIn(key, refs(target, reverse))
                            self.assertIn(DOCTOR, refs(target, "author"))
                            self.assertIn((edge, peer), edges)
                            links = {urljoin(url, h) for h in doc.xpath('//article//a/@href')}
                            self.assertTrue(links & refs(target, "url"))
