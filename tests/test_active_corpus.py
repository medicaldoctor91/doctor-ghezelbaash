"""A homepage can contain a full guide. Its article projections keep their own identities."""
from copy import deepcopy
from collections import Counter
import json
import unittest

from lxml import html

from tools import pages


class ActiveCorpus(unittest.TestCase):
    def setUp(self):
        self.home = pages.ORIGIN + "/"
        self.article = self.home + "subject"
        self.urls = {self.home, self.article}
        self.doc = html.document_fromstring(
            '<html lang="en"><head><title>Profile</title></head>'
            '<body><h1>Saeed Ghezelbash</h1><h2 id="q">Example question</h2>'
            '<p>Example answer</p></body></html>')
        self.person = {"@id": "#saeed-ghezelbash", "@type": "IndividualPhysician",
                       "name": [{"@value": "Saeed Ghezelbash", "@language": "en"}],
                       "identifier": {"@id": "credential"}}
        self.profile = {"@id": "profile", "@type": ["ProfilePage", "MedicalWebPage"],
                        "mainEntity": {"@id": "#saeed-ghezelbash"}, "url": {"@id": "/"},
                        "inLanguage": "en", "author": {"@id": "#saeed-ghezelbash"},
                        "reviewedBy": {"@id": "#saeed-ghezelbash"}}
        self.breadcrumb = {"@id": "crumbs", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": {"@id": "/"}},
            {"@type": "ListItem", "position": 2, "name": "Subject", "item": {"@id": "subject"}}]}
        self.question = {"@id": "subject#question", "@type": "Question", "url": {"@id": "subject#q"},
                         "name": {"@value": "Example question", "@language": "en"},
                         "isPartOf": {"@id": "profile"}, "acceptedAnswer": {"@id": "subject#answer"}}
        self.answer = {"@id": "subject#answer", "@type": "Answer",
                       "text": {"@value": "Example answer", "@language": "en"}}
        self.corpus = {"@context": {"@base": self.home, "@vocab": "https://schema.org/"},
                       "@graph": [self.profile, self.person, self.breadcrumb, self.question, self.answer,
                                  {"@id": pages.DATASET, "@type": "Dataset"},
                                  {"@id": "credential", "@type": "PropertyValue", "propertyID": "IRIMC",
                                   "value": {"@value": "167430"}},
                                  {"@id": "subject#page", "@type": "WebPage",
                                   "url": {"@id": "subject"}, "breadcrumb": {"@id": "crumbs"}}]}
        self.script = self.add(self.corpus)

    def add(self, data, mime="application/ld+json"):
        script = html.Element("script", type=mime)
        script.text = json.dumps(data)
        self.doc.find("head").append(script)
        return script

    def check(self):
        self.script.text = json.dumps(self.corpus)
        stats = Counter()
        self.assertEqual(0, pages.check_schema(self.doc, self.home, self.urls, stats))
        self.assertEqual(stats["corpus_questions"], 1)

    def test_corpus_with_language_values_and_foreign_breadcrumb_owner(self):
        self.check()
        self.breadcrumb["itemListElement"][-1]["item"] = {"@id": "/"}
        with self.assertRaisesRegex(ValueError, "breadcrumb ends"):
            self.check()

    def test_corpus_question_requires_guide_and_article(self):
        self.question.pop("isPartOf")
        with self.assertRaisesRegex(ValueError, "different page"):
            self.check()
        self.question["isPartOf"] = {"@id": "profile"}
        self.question["url"] = {"@id": "absent#q"}
        with self.assertRaisesRegex(ValueError, "different page"):
            self.check()

    def test_corpus_visible_text_remains_required(self):
        self.answer["text"]["@value"] = "Only in the metadata"
        with self.assertRaisesRegex(ValueError, "answer absent"):
            self.check()

    def test_supplemental_foreign_question_is_not_part_of_the_corpus(self):
        other = dict(self.question, **{"@context": "https://schema.org", "@id": "subject#another"})
        self.add(other)
        with self.assertRaisesRegex(ValueError, "different page"):
            self.check()

    def test_profile_conflict_in_a_supplemental_script(self):
        self.add({"@context": "https://schema.org", "@id": "profile", "mainEntity": {
            "@id": "#other-person", "@type": "Person"}})
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            self.check()

    def test_localized_name_and_reviewer(self):
        self.profile.pop("reviewedBy")
        with self.assertRaisesRegex(ValueError, "reviewedBy"):
            self.check()
        self.profile["reviewedBy"] = {"@id": "#saeed-ghezelbash"}
        self.person["name"][0]["@value"] = "Different person"
        with self.assertRaisesRegex(ValueError, "name absent"):
            self.check()

    def test_active_reader_graph_order_and_supplements(self):
        copy = deepcopy(self.corpus)
        copy["@graph"].reverse()
        meta = {"schemaVersion": 3, "scripts": [{"id": "another-id", "document": copy}]}
        pages.check_reader_metadata(self.doc, meta)
        supplement = {"@context": "https://schema.org", "@type": "WebSite", "name": "A site"}
        self.add(supplement)
        with self.assertRaisesRegex(ValueError, "stale Reader active"):
            pages.check_reader_metadata(self.doc, meta)
        meta["scripts"].append({"document": supplement})
        pages.check_reader_metadata(self.doc, meta)
        copy["@graph"].pop()
        with self.assertRaisesRegex(ValueError, "stale Reader dataset"):
            pages.check_reader_metadata(self.doc, meta)

    def test_missing_or_duplicate_reader_corpus(self):
        entry = {"document": self.corpus}
        for records in ([], [entry, entry]):
            with self.assertRaisesRegex(ValueError, "dataset"):
                pages.check_reader_metadata(self.doc, {"schemaVersion": 3, "scripts": records})
        self.add(self.corpus, "application/json")
        with self.assertRaisesRegex(ValueError, "inert"):
            pages.check_reader_metadata(self.doc, {"schemaVersion": 3, "scripts": [entry]})

    def test_dataset_description_alone_is_not_a_scientific_corpus(self):
        card = deepcopy(self.corpus)
        card['@graph'] = [node for node in card['@graph']
                          if not pages.types(node) & {'Question', 'Answer'}]
        self.assertFalse(list(pages.corpus_documents([card])))
        self.assertEqual(len(list(pages.corpus_documents([self.corpus]))), 1)
