"""Positive and negative controls for the current site's structured markup."""
import unittest
from pathlib import Path

from lxml import html

from tools import microdata, pages, relationships


class StructuredReview(unittest.TestCase):
    def test_active_inline_documents(self):
        doc = html.document_fromstring('''
            <script type="application/ld+json">{"name":"active"}</script>
            <template><script type="application/ld+json">{"name":"template"}</script></template>
            <noscript><script type="application/ld+json">{"name":"fallback"}</script></noscript>
            <script type="application/ld+json" src="external">{"name":"external"}</script>
        ''')
        self.assertEqual(pages.active_documents(doc), [{"name": "active"}])

    def test_microdata_type_and_name(self):
        url = pages.ORIGIN + "/example"
        doc = html.document_fromstring(f'''
            <article itemscope itemid="{url}" itemtype="https://schema.org/WebPage">
                <h1 itemprop="name">Example</h1>
            </article>
        ''')
        node = {"@type": "WebPage", "url": url, "https://schema.org/name": "Example"}
        microdata.check(doc, url, {url: node})
        for field in ("name", "https://schema.org/name"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "differs"):
                microdata.check(doc, url, {url: {**node, field: "Other"}})
        doc.xpath("//article")[0].set("itemtype", "WebPage")
        with self.assertRaisesRegex(ValueError, "absolute"):
            microdata.check(doc, url, {url: node})

    def test_additional_medical_reviewer(self):
        url = pages.ORIGIN + "/example"
        doc = html.document_fromstring('<html lang="en"><body>Example</body></html>')
        person = {"@type": "Person", "@id": pages.DOCTOR,
                  "identifier": {"propertyID": "IRIMC", "value": "167430"}}
        page = {"@context": "https://schema.org", "@type": "MedicalWebPage",
                "url": url, "inLanguage": "en", "mainEntity": {"@type": "Article"},
                "author": person, "reviewedBy": {"@id": pages.DOCTOR}}
        pages.check_schema(doc, url, {url}, source=[page])
        for field in ("reviewedBy", "https://schema.org/reviewedBy"):
            bad = {**page, field: [page["reviewedBy"], {"@id": "#unverified"}]}
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "reviewedBy"):
                pages.check_schema(doc, url, {url}, source=[bad])

    def test_practice_and_employment(self):
        import json
        root = Path(__file__).resolve().parents[1] / "dist"
        source = json.loads((root / "graph.jsonld").read_bytes())
        _, edition = pages.collect_nodes([source], relationships.HOME)
        doctor = pages.DOCTOR
        office, = (relationships.refs(edition[doctor], "practicesAt") &
                   relationships.refs(edition[doctor], "owns"))
        doc = pages.load_page(root / "index.html")
        _, named = pages.collect_nodes(pages.active_documents(doc), relationships.HOME)
        relationships.check_pair(named, edition, office)
        extra = {"@id": "https://example.invalid/unsupported"}
        for subject, field, value in ((doctor, "practicesAt", {"@value": office}),
                                      (doctor, "worksFor", extra), (office, "employee", extra)):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                amended = {**named, subject: {**named[subject], field: value}}
                relationships.check_pair(amended, edition, office)
