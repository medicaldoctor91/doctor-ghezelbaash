"""Positive extensions and isolated regressions in delivered documents."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from lxml import html

from tools import pages


class PageTests(unittest.TestCase):
    def setUp(self):
        self.url = pages.ORIGIN + "/new"
        self.doc = html.document_fromstring(
            f'<html lang="en"><head><title>New</title><meta name="viewport" content="width=device-width"><link rel="canonical" href="{self.url}">'
            '</head><body><h1 id="title">New</h1><p>Question?</p><p>Answer.</p></body></html>'
        )

    def test_new_page_is_not_a_count_regression(self):
        self.assertTrue(pages.validate_html(self.doc, self.url))
        self.assertEqual(pages.check_schema(self.doc, self.url, {self.url}), 0)
        self.assertEqual(pages.route(Path("new/index.html")), "/new/")

    def test_invalid_lang(self):
        for tag in ("", "fa_IR", "en--US"):
            self.doc.set("lang", tag)
            with self.assertRaisesRegex(ValueError, "lang"):
                pages.validate_html(self.doc, self.url)

    def test_arabic_script_direction(self):
        self.doc.set("lang", "ckb-IQ")
        with self.assertRaisesRegex(ValueError, "RTL"):
            pages.validate_html(self.doc, self.url)
        self.doc.set("dir", "rtl")
        self.assertTrue(pages.validate_html(self.doc, self.url))

    def test_canonical_must_match_route(self):
        with self.assertRaisesRegex(ValueError, "canonical"):
            pages.validate_html(self.doc, pages.ORIGIN + "/other")

    def test_body_comparison_ignores_script_but_keeps_disclosures(self):
        original = pages.text_view(self.doc)
        body = self.doc.find("body")
        body.append(html.fragment_fromstring("<script>1</script>"))
        self.assertEqual(original, pages.text_view(self.doc))
        body.append(html.fragment_fromstring("<details>More</details>"))
        self.assertNotEqual(original, pages.text_view(self.doc))

    def test_stale_answer_or_hidden_claim(self):
        qa = {"@context": "https://schema.org", "@type": "Question", "name": "Question?",
              "acceptedAnswer": {"@type": "Answer", "text": "Answer."}}
        script = html.fragment_fromstring('<script type="application/ld+json"></script>')
        self.doc.find("body").append(script)
        script.text = json.dumps(qa)
        self.assertEqual(pages.check_schema(self.doc, self.url, set()), 1)
        self.doc.xpath("//p")[1].set("hidden", "")
        with self.assertRaisesRegex(ValueError, "answer absent"):
            pages.check_schema(self.doc, self.url, set())

    def test_conflicting_physician_identifier(self):
        registration = {"propertyID": "Iran Medical Council code", "value": "167430"}
        pages.verify_registration({"identifier": registration}, {})
        conflict = dict(registration, value="9999")
        with self.assertRaisesRegex(ValueError, "registration"):
            pages.verify_registration({"identifier": [registration, conflict]}, {})

    def test_breadcrumb_cycles_back_to_home(self):
        home = pages.ORIGIN + "/"
        node = {"itemListElement": [{"position": 1, "name": "Home", "item": home},
                                    {"position": 2, "name": "New", "item": home}]}
        with self.assertRaisesRegex(ValueError, "ends on another"):
            pages.check_breadcrumb(node, self.url, {home, self.url})

    def test_new_search_record_and_broken_fragment(self):
        ids = {"/": {"title": self.doc.get_element_by_id("title")}}
        data = {"anchors": {"title": "/#title"}, "records": [{"id": "title", "href": "/#title", "text": "New"}]}
        self.assertEqual(pages.check_search(data, ids), 1)
        data["anchors"]["title"] = "/#not-a-target"
        with self.assertRaisesRegex(ValueError, "destination"):
            pages.check_search(data, ids)

    def test_same_origin_anchor_integrity(self):
        ids = {"/new": {"title"}}
        self.assertEqual(pages.check_fragments([("/new", "#title"), ("/", "/new#%74itle")], ids), 2)
        self.assertEqual(pages.check_fragments([("/new", "#:~:text=Hello"), ("/new", "#top")], ids), 0)
        with self.assertRaisesRegex(ValueError, "missing anchor"):
            pages.check_fragments([("/", "/new#removed")], ids)

    def test_image_alt_and_mobile_viewport(self):
        image = html.Element("img", src="/image.webp")
        self.doc.find("body").append(image)
        with self.assertRaisesRegex(ValueError, "alt"):
            pages.validate_html(self.doc, self.url)
        image.set("alt", "")
        self.assertTrue(pages.validate_html(self.doc, self.url))
        self.doc.xpath("//meta")[0].drop_tree()
        with self.assertRaisesRegex(ValueError, "viewport"):
            pages.validate_html(self.doc, self.url)

    def test_duplicate_sitemap_route(self):
        with TemporaryDirectory() as directory:
            row = f"<url><loc>{pages.ORIGIN}/</loc></url>"
            Path(directory, "sitemap.xml").write_text(
                f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{row}{row}</urlset>'
            )
            with self.assertRaisesRegex(ValueError, "duplicate"):
                pages.sitemap(Path(directory))


class SchemaVariants(unittest.TestCase):
    """Equivalent structural encodings and incorrect public claims."""

    def setUp(self):
        self.url = pages.ORIGIN + "/"
        self.doc = html.document_fromstring(
            '<html lang="en"><head><title>Profile</title></head>'
            '<body><h1>Dr. Saeed Ghezelbash</h1><h2 id="q">Question?</h2><p>Answer.</p></body></html>'
        )
        self.license = {"@id": "#new-credential", "@type": "PropertyValue",
                        "propertyID": "شماره نظام پزشکی", "value": "۱۶۷۴۳۰"}
        self.person = {"@id": "#saeed-ghezelbash", "@type": ["IndividualPhysician", "Person"],
                       "name": "Dr. Saeed Ghezelbash", "identifier": self.license}
        self.profile = {"@type": ["WebPage", "ProfilePage"], "@id": "#profile", "url": self.url,
                        "mainEntity": self.person, "inLanguage": ["en", "fa"]}
        self.full = {"@graph": [{"@id": "#an-entity"}]}

    def add(self, data, *, ident=None, active=True):
        script = html.Element("script", type="application/ld+json" if active else "application/json")
        if ident:
            script.set("id", ident)
        script.text = json.dumps(data)
        self.doc.find("head").append(script)
        return script

    @staticmethod
    def schema(**data):
        return {"@context": "https://schema.org", **data}

    def test_inline_person_and_localized_credential(self):
        self.add(self.schema(**self.profile))
        self.assertEqual(pages.check_schema(self.doc, self.url, {self.url}), 0)

    def test_references_and_supplemental_declarations(self):
        self.add(self.schema(**{"@graph": [
            {"@id": "#profile", "@type": "ProfilePage", "url": self.url},
            {"@id": "#profile", "inLanguage": "en", "mainEntity": [{"@id": pages.DOCTOR}]},
            {"@id": pages.DOCTOR, "name": "Dr. Saeed Ghezelbash", "@type": "Person"},
        ]}), ident="new-profile")
        self.add(self.schema(**{"@id": pages.DOCTOR, "identifier": {"@id": "#new-credential"}}))
        self.add(self.schema(**self.license))
        self.assertEqual(pages.check_schema(self.doc, self.url, {self.url}), 0)

    def test_conflicting_registration_cannot_be_overwritten_by_later_script(self):
        self.add(self.schema(**self.profile))
        self.add(self.schema(**dict(self.license, value="1234")))
        with self.assertRaisesRegex(ValueError, "registration"):
            pages.check_schema(self.doc, self.url, {self.url})

    def test_wrong_profile_subject_even_with_correct_number(self):
        self.person["@id"] = "#unrelated-person"
        self.add(self.schema(**self.profile))
        with self.assertRaisesRegex(ValueError, "identity"):
            pages.check_schema(self.doc, self.url, {self.url})

    def test_schema_wrong_canonical(self):
        self.add(self.schema(**dict(self.profile, url=self.url + "somewhere")))
        with self.assertRaisesRegex(ValueError, "canonical"):
            pages.check_schema(self.doc, self.url, {self.url})

    def test_inline_qa_and_referenced_answer(self):
        url = self.url + "questions"
        faq = {"@type": "FAQPage", "url": url, "mainEntity": [
            {"@type": ["Question"], "name": "Question?", "url": "#q", "acceptedAnswer": {"@id": "#a"}}
        ]}
        self.add(self.schema(**faq))
        answer = self.schema(**{"@type": "Answer", "@id": "#a", "text": "Answer."})
        script = self.add(answer)
        self.assertEqual(pages.check_schema(self.doc, url, {url}), 1)
        script.text = json.dumps(dict(answer, text="Unpublished claim."))
        with self.assertRaisesRegex(ValueError, "answer absent"):
            pages.check_schema(self.doc, url, {url})

    def test_reader_renamed_or_anonymous_scripts_and_reordered_graph(self):
        self.add(self.full, ident="new-inert-id", active=False)
        self.add(self.schema(**self.profile), ident="new-active-id")
        self.add(self.schema(**{"@id": "#site", "@type": "WebSite"}))
        split = [self.license, dict(self.person, identifier={"@id": "#new-credential"}),
                 dict(self.profile, mainEntity={"@id": pages.DOCTOR}), {"@type": "WebSite", "@id": "#site"}]
        meta = {"canonicalGraph": {"text": json.dumps(self.full)},
                "scripts": [{"id": "reader-profile", "document": self.schema(**{"@graph": split})}]}
        pages.check_reader_metadata(self.doc, meta)
        split[1]["name"] = "Unrelated name"
        with self.assertRaisesRegex(ValueError, "stale Reader active"):
            pages.check_reader_metadata(self.doc, meta)

    def test_article_wrappers_do_not_change_reader_content(self):
        article = '<article><h1 id="guide">Guide</h1></article>'
        first = html.document_fromstring(f"<main>{article}</main>")
        wrapped = html.document_fromstring(f"<div><section>{article}</section></div>")
        self.assertEqual(pages.article_content(first), pages.article_content(wrapped))

    def test_nonclinical_reader_page_does_not_require_physical_provider(self):
        self.doc.find("head").append(html.Element("meta", name="guide-reader-resource", content="/guide.json"))
        url = self.url + "topics"
        self.add(self.schema(**{"@type": "CollectionPage", "url": url, "name": "Topics"}))
        self.assertEqual(pages.check_schema(self.doc, url, {url}), 0)

    def test_medical_reviewer_must_be_the_verified_physician(self):
        url = self.url + "medical"
        page = {"@type": ["MedicalWebPage", "WebPage"], "url": url, "inLanguage": "en",
                "mainEntity": {"@type": "Article"}, "author": dict(self.person, **{"@id": pages.DOCTOR}),
                "reviewedBy": {"@id": pages.DOCTOR}}
        script = self.add(self.schema(**page))
        self.assertEqual(pages.check_schema(self.doc, url, {url}), 0)
        script.text = json.dumps(self.schema(**dict(page, reviewedBy={"@id": "#someone-else"})))
        with self.assertRaisesRegex(ValueError, "physician reviewedBy"):
            pages.check_schema(self.doc, url, {url})
