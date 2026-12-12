"""Positive extensions and rejected regressions in public projections."""
import json
from pathlib import Path
import unittest

from lxml import html
from pyshacl import validate
from rdflib import Graph, RDF, URIRef

from tools import evidence, pages
from tools.semantic import DOC, SC


class CrawlPolicy(unittest.TestCase):
    public = {pages.ORIGIN + path for path in ("/", "/new", "/details/new")}

    def test_disallow_all_and_path_block(self):
        for pattern in ("/", "/new$", "/details/*", "/*new$"):
            with self.subTest(pattern=pattern), self.assertRaisesRegex(ValueError, "blocks"):
                pages.check_crawl("User-agent: *\nDisallow: " + pattern, self.public)

    def test_agent_groups_and_longest_match(self):
        rules = """User-agent: *
        Disallow: /
        User-agent: Googlebot
        User-agent: OtherBot
        Disallow: /details
        Disallow: /new
        User-agent: GoogleBot
        Allow: /details/new$
        Allow: /new # equal priority
        """
        pages.check_crawl(rules, self.public)
        with self.assertRaisesRegex(ValueError, "blocks"):
            pages.check_crawl(rules, self.public, "otherbot")
        with self.assertRaisesRegex(ValueError, "blocks"):
            pages.check_crawl(rules, self.public, "anotherbot")

    def test_nonpublic_restrictions_and_literal_characters(self):
        pages.check_crawl("User-agent: *\nDisallow: /private\nDisallow: /?ew", self.public)
        pages.check_crawl("User-agent: ExampleBot\nDisallow: /", self.public)
        with self.assertRaisesRegex(ValueError, "blocks"):
            pages.check_crawl("User-agent: *\nDisallow: /%6Eew", self.public)

    def test_bot_specific_meta_noindex(self):
        doc = html.document_fromstring(
            '<html lang="en"><head><title>One</title><meta name="viewport" content="width=device-width">'
            '<meta name="GoogleBot" content="noindex"></head><body><h1>One</h1></body></html>')
        self.assertFalse(pages.validate_html(doc, pages.ORIGIN + "/one"))
        doc.xpath("//meta[@name='GoogleBot']")[0].set("content", "index, max-image-preview: none")
        doc.find("head").append(html.Element("link", rel="canonical", href=pages.ORIGIN + "/one"))
        self.assertTrue(pages.validate_html(doc, pages.ORIGIN + "/one"))


class ActiveClaims(unittest.TestCase):
    def setUp(self):
        self.url = pages.ORIGIN + "/test"
        self.office = pages.ORIGIN + "/office"
        self.graph = {pages.DOCTOR: {"owns": [{"@id": self.office}], "practicesAt": {"@id": self.office}}}
        self.facts, self.questions, self.nodes = {}, {}, []
        for number in ("one", "two"):
            q, a = self.url + "#q" + number, self.url + "#a" + number
            label, text = "Q " + number, "A " + number
            fact = dict(questionId=q, answerId=a, question=label, answer=text,
                        sourceUrl=self.url, htmlUrl=self.url + "#" + number, physicianId=pages.DOCTOR)
            self.facts[a], self.questions[q] = fact, [fact]
            self.nodes.extend([{"@type": "Question", "@id": q, "name": label, "acceptedAnswer": {"@id": a}},
                               {"@type": "Answer", "@id": a, "text": text, "author": {"@id": pages.DOCTOR}}])

    def check(self):
        # Distribute the declarations across scripts. The same page contains
        # both answers, so a mere substring test cannot detect a swap.
        doc = html.document_fromstring("<body><p>Q one A one</p><p>Q two A two</p></body>")
        for node in self.nodes:
            script = html.Element("script", type="application/ld+json")
            script.text = json.dumps({"@context": "https://schema.org", **node})
            doc.find("body").append(script)
        evidence.check_public_claims(doc, self.url, self.graph, self.facts, self.questions)

    def test_reassigned_answers_with_identical_text_inventory(self):
        self.check()
        a, b = self.nodes[0], self.nodes[2]
        a["acceptedAnswer"], b["acceptedAnswer"] = b["acceptedAnswer"], a["acceptedAnswer"]
        with self.assertRaisesRegex(ValueError, "answer conflict"):
            self.check()

    def test_stale_author_and_answer(self):
        self.nodes[1]["author"] = {"@id": self.office}
        with self.assertRaisesRegex(ValueError, "author"):
            self.check()
        self.nodes[1].pop("author")
        self.nodes[1]["text"] = "A two"
        with self.assertRaisesRegex(ValueError, "answer conflict"):
            self.check()

    def test_unrelated_faq_and_anonymous_inline_answer(self):
        inline = self.nodes.pop(1)
        inline.pop("@id")
        self.nodes[0]["acceptedAnswer"] = inline
        self.nodes.append({"@type": "Question", "name": "Contact?",
                           "acceptedAnswer": {"@type": "Answer", "text": "Contact the office"}})
        self.check()

    def test_practice_is_not_the_employer(self):
        self.nodes.append({"@id": pages.DOCTOR, "worksFor": {"@id": "https://example.org/other"}})
        self.check()
        for node in ({"@id": pages.DOCTOR, "worksFor": {"@id": "/office"}},
                     {"@id": pages.DOCTOR, "schema:affiliation": self.office},
                     {"@id": self.office, "employee": {"@id": pages.DOCTOR}},
                     {"@id": self.office, "sameAs": pages.DOCTOR}):
            with self.subTest(node=node), self.assertRaisesRegex(ValueError, "conflict"):
                self.nodes[-1] = node
                self.check()

    def test_profile_guard_scope(self):
        page, other = "https://example.org/profile", "https://example.org/author"
        self.nodes.append({"@id": page, "@type": "ProfilePage", "mainEntity": {"@id": other}})
        self.check()
        self.graph[page] = {"mainEntity": {"@id": pages.DOCTOR}}
        with self.assertRaisesRegex(ValueError, "profile subject"):
            self.check()

    def test_unrelated_profile_in_rdf_and_conflicting_physician_subjects(self):
        shapes = Graph().parse(Path(__file__).resolve().parents[1] / "dist" / "shapes.ttl")
        data = Graph()
        profile, other = URIRef("https://example.org/profile"), URIRef("https://example.org/author")
        data.add((profile, RDF.type, SC.ProfilePage))
        data.add((profile, SC.mainEntity, other))
        data.add((other, RDF.type, SC.Person))

        def conforms():
            return validate(data, shacl_graph=shapes, focus_nodes=[profile])[0]

        self.assertTrue(conforms())
        data.add((profile, SC.mainEntity, DOC))
        self.assertFalse(conforms())
        data.remove((profile, SC.mainEntity, DOC))
        data.add((DOC, SC.mainEntityOfPage, profile))
        self.assertFalse(conforms())
        data.remove((DOC, SC.mainEntityOfPage, profile))
        data.add((profile, SC.about, DOC))
        self.assertFalse(conforms())
