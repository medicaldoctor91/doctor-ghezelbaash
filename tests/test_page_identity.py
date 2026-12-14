"""Paired controls for the physician's own link and its page context."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lxml import html

from tools import check_upgrade, page_identity as identity, pages

HOME = pages.ORIGIN + '/'
URL = HOME + 'story'
PERSON = {'@id': pages.DOCTOR, '@type': ['Person', 'IndividualPhysician'], 'name': 'Doctor'}
DIRECT = {**PERSON, 'url': HOME}
LINK = {'@context': {'url': {'@id': 'http://schema.org/url', '@type': '@id'}},
        '@id': pages.DOCTOR, 'url': HOME}
CREDIT = (f'<div itemscope itemid="{pages.DOCTOR}" itemtype="https://schema.org/Person" '
          'itemref="byline"></div><a id="byline" href="/" itemprop="url">Doctor</a>')


def page(*nodes, body=''):
    script = json.dumps({'@context': 'https://schema.org', '@graph': nodes})
    return f'<script type="application/ld+json">{script}</script><body>{body}</body>'


def read(*nodes, body=''):
    return identity.inspect(html.document_fromstring(page(*nodes, body=body)), URL)


def trail():
    return [
        {'@type': 'MedicalWebPage', '@id': '#page', 'url': URL, 'breadcrumb': {'@id': '#trail'}},
        {'@type': 'BreadcrumbList', '@id': '#trail', 'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': {'@id': HOME}},
            {'@type': 'ListItem', 'position': 2, 'name': 'Story', 'item': {'@id': URL}},
        ]},
    ]


class PhysicianURL(TestCase):
    def test_current_split_and_migration_to_one_link(self):
        current = read(DIRECT, body=CREDIT)
        self.assertEqual((current.ld_kind, current.md_link), ('literal', True))
        upgraded = read(LINK, PERSON)
        self.assertEqual(upgraded, read(PERSON, LINK))
        self.assertEqual((upgraded.ld_kind, upgraded.md_link), ('IRI', False))
        self.assertTrue(read(LINK, PERSON, body=CREDIT).md_link)
        self.assertEqual(identity.compare({URL: current}, {URL: upgraded})[0]['page'], URL)
        self.assertFalse(identity.compare({URL: current}, {URL: current}))

    def test_losing_coercion_and_implicit_term_both_fail(self):
        for term, error in [({'@id': 'http://schema.org/url'}, 'Lost physician URL IRI'),
                            ({'@type': '@id'}, 'Implicit URI context mapping url')]:
            with self.subTest(term=term), self.assertRaisesRegex(ValueError, error):
                read(PERSON, {**LINK, '@context': {'url': term}})

    def test_other_owners_text_and_inert_markup_cannot_supply_the_link(self):
        for body in ('', CREDIT.replace(pages.DOCTOR, '#office'),
                     CREDIT.replace('href="/"', 'href="/office"'),
                     CREDIT.replace('href="/"', 'href="http://www.ghezelbaash.ir/"'),
                     f'<template>{CREDIT}</template>', f'<noscript>{CREDIT}</noscript>',
                     CREDIT.replace('<a ', f'<meta content="{HOME}" ').replace('Doctor</a>', '')):
            with self.subTest(body=body), self.assertRaises(ValueError):
                read(DIRECT, body=body)
        with self.assertRaises(ValueError):
            read(PERSON, body=CREDIT)
        with self.assertRaises(ValueError):
            read(DIRECT, {**LINK, '@id': '#other'})

    def test_exact_iri_and_no_parallel_literal(self):
        for other in (DIRECT, {**LINK, 'url': HOME + 'office'},
                      {**LINK, 'url': HOME.replace('https:', 'http:')},
                      {**PERSON, 'url': {'@id': '_:blank'}}):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError, 'physician JSON-LD URL'):
                read(LINK, other)
        with self.assertRaises(ValueError):
            read({**LINK, 'url': HOME + 'office'})

    def test_tagged_literal_is_not_the_existing_plain_string(self):
        for extra in ({'@language': 'fa'}, {'@type': 'https://schema.org/Text'}):
            with self.subTest(extra=extra), self.assertRaisesRegex(ValueError, 'URL literal type'):
                read({**PERSON, 'url': {'@value': HOME, **extra}}, body=CREDIT)

    def test_rollback_is_per_shared_page_in_both_modes(self):
        migrated, current, unrelated = read(LINK, PERSON), read(DIRECT, body=CREDIT), read(*trail())
        for mixed in (False, True):
            for invalid in (current, unrelated):
                with self.subTest(mixed=mixed, invalid=invalid), self.assertRaises(ValueError):
                    identity.compare({URL: migrated}, {URL: invalid, HOME: migrated}, mixed=mixed)
        self.assertFalse(identity.compare({URL: migrated}, {HOME: unrelated}, mixed=True))

    def test_object_form_is_reported_even_with_same_rdf(self):
        a = read(PERSON, LINK, *trail())
        b = read({**PERSON, 'url': {'@id': HOME}}, *trail())
        self.assertEqual(a.ld_kind, b.ld_kind)
        row, = identity.compare({URL: a}, {URL: b})
        self.assertTrue(row['object_url'] and row['breadcrumb'])
        self.assertEqual(identity.compare({}, {URL: b}, mixed=True), [row])

    def test_validation_and_comparison_check_the_actual_page(self):
        with TemporaryDirectory() as tmp, patch.object(pages, 'sitemap', return_value={URL}):
            root = Path(tmp)
            file = root / 'story.html'
            file.write_text(page(PERSON, LINK))
            self.assertEqual(identity.validate(root)['physician_ld'], {'IRI': 1})
            self.assertEqual(check_upgrade.collect(root, {URL})[-1][URL].ld_kind, 'IRI')
            file.write_text(page(DIRECT))
            for check in (lambda: identity.validate(root), lambda: check_upgrade.collect(root, {URL})):
                with self.assertRaisesRegex(ValueError, 'Lost physician URL IRI'):
                    check()


class Breadcrumbs(TestCase):
    def test_order_comes_from_positions_and_final_item_can_be_implicit(self):
        owner, crumbs = trail()
        old = read(owner, crumbs)
        self.assertEqual(old.trails, {(HOME, URL)})
        crumbs['itemListElement'][1].pop('item')
        crumbs['itemListElement'].reverse()
        self.assertEqual(old, read(crumbs, owner))

    def test_removed_binding_shadowed_terms_and_changed_destination(self):
        old = {URL: read(*trail())}
        owner, crumbs = trail()
        owner.pop('breadcrumb')
        for nodes in ([], [owner, crumbs]):
            with self.assertRaisesRegex(ValueError, 'breadcrumb'):
                identity.compare(old, {URL: read(*nodes)})
        for term in ('item', 'breadcrumb', 'BreadcrumbList'):
            owner, crumbs = trail()
            for node in (owner, crumbs):
                node['@context'] = {term: 'https://example.org/' + term}
            with self.subTest(term=term), self.assertRaisesRegex(ValueError, 'breadcrumb'):
                identity.compare(old, {URL: read(owner, crumbs)})
        owner, crumbs = trail()
        crumbs['itemListElement'][0]['item'] = {'@id': HOME + 'guide'}
        changed = {URL: read(owner, crumbs)}
        with self.assertRaisesRegex(ValueError, 'breadcrumb'):
            identity.compare(old, changed)
        self.assertFalse(identity.compare(old, changed, mixed=True))

    def test_literal_reference_or_empty_target_cannot_mimic_a_trail(self):
        owner, crumbs = trail()
        owner['breadcrumb'] = {'@value': URL + '#trail'}
        with self.assertRaisesRegex(ValueError, 'breadcrumb'):
            read(owner, crumbs)
        for key, value in [('name', {'@id': HOME + 'image'}), ('item', ''),
                           ('position', 1), ('position', {'@id': '#two'})]:
            owner, crumbs = trail()
            crumbs['itemListElement'][1][key] = value
            with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, 'breadcrumb'):
                read(owner, crumbs)
