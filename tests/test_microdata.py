"""Detect conflicting entities even when every referenced URL exists."""
import unittest

from lxml import html
from tools.microdata import check

URL = 'https://example.org/'
PROFILE = URL + 'profile'
DOCTOR = URL + '#doctor'
OFFICE = URL + 'office'


class MicrodataTests(unittest.TestCase):
    def setUp(self):
        self.nodes = {
            PROFILE: {'@type': 'ProfilePage', 'url': URL, 'mainEntity': {'@id': DOCTOR}},
            DOCTOR: {'@type': ['Person', 'IndividualPhysician'], 'name': [{'@value': 'پزشک', '@language': 'fa'}],
                     'practicesAt': {'@id': OFFICE}, 'url': URL},
            OFFICE: {'@type': 'PhysiciansOffice', 'name': 'مطب'},
        }
        self.doc = html.document_fromstring(f'''<main>
            <article itemscope itemtype="https://schema.org/ProfilePage" itemid="{PROFILE}">
            <header itemscope itemprop="mainEntity" itemtype="https://schema.org/Person"
                    itemid="{DOCTOR}" itemref="profile-link">
            <span itemprop="name">پزشک</span>
            <div itemprop="practicesAt" itemscope itemtype="https://schema.org/PhysiciansOffice"
                 itemid="{OFFICE}"><span itemprop="name">مطب</span></div></header></article>
            <a id="profile-link" href="/" itemprop="url">وبسایت</a></main>''')

    def test_language_and_referenced_url(self):
        self.assertEqual(check(self.doc, URL, self.nodes), (3, 5))

    def test_only_edge_whitespace_in_display_names_is_ignored(self):
        name = self.doc.xpath('//span[@itemprop="name"]')[0]
        name.text = '  پزشک  '
        check(self.doc, URL, self.nodes)
        name.text = 'پز شک'
        with self.assertRaisesRegex(ValueError, 'name'):
            check(self.doc, URL, self.nodes)

    def test_mixed_identity_and_stale_claim(self):
        header = self.doc.xpath('//header')[0]
        header.set('itemid', OFFICE)
        with self.assertRaisesRegex(ValueError, 'mainEntity'):
            check(self.doc, URL, self.nodes)
        header.set('itemid', DOCTOR)
        header.xpath('span')[0].text = 'نام دیگر'
        with self.assertRaisesRegex(ValueError, 'name'):
            check(self.doc, URL, self.nodes)

    def test_lost_reference_and_link_value(self):
        header = self.doc.xpath('//header')[0]
        header.set('itemref', 'gone')
        with self.assertRaisesRegex(ValueError, 'Unresolved'):
            check(self.doc, URL, self.nodes)
        header.set('itemref', 'profile-link')
        self.doc.get_element_by_id('profile-link').set('href', OFFICE)
        with self.assertRaisesRegex(ValueError, 'url'):
            check(self.doc, URL, self.nodes)

    def test_publisher_must_be_attached_to_the_page(self):
        from tools.pages import DOCTOR as physician
        doc = html.document_fromstring(f'''<article itemscope itemtype="https://schema.org/WebPage"
            itemid="{PROFILE}"><span itemscope itemprop="author publisher"
            itemtype="https://schema.org/Person" itemid="{physician}"></span></article>''')
        names = {PROFILE: {'@type': 'WebPage', 'url': URL,
                           'publisher': {'@id': physician}, 'author': {'@id': physician}},
                 physician: {'@type': 'Person'}}
        check(doc, URL, names)
        doc.xpath('//span')[0].set('itemprop', 'author')
        with self.assertRaisesRegex(ValueError, 'publisher'):
            check(doc, URL, names)
