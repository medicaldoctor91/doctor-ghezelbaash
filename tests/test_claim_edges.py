"""Paired controls for semantic equivalence, identity drift and Reader scope."""
import json
from unittest import TestCase
from unittest.mock import patch

from lxml import html

from tools import claim_edges, pages
from tools.check_upgrade import answer_edges, preserve_roles, role_bindings

URL = 'https://example.org/story'
DOC = pages.DOCTOR


def doc(*nodes, body=''):
    scripts = ''.join('<script type="application/ld+json">' + json.dumps(data) + '</script>'
                      for data in nodes)
    return html.document_fromstring(f'<html><head>{scripts}</head><body>{body}</body></html>')


def node(**extra):
    return {'@context': 'https://schema.org', '@id': '#story', **extra}


class ClaimEdges(TestCase):
    def test_iri_coercion_alias_and_literal_are_distinct(self):
        explicit = doc(node(author={'@id': '#doctor'}))
        before = role_bindings(explicit, URL)
        self.assertEqual(before, {('ld', URL + '#story', 'author', URL + '#doctor')})
        term = {'@id': 'https://schema.org/author', '@type': '@id'}
        new = node(**{'@context': {'by': term}, 'by': '#doctor'})
        self.assertEqual(before, role_bindings(doc(new), URL))
        self.assertNotEqual(claim_edges.project(explicit, URL)[-1],
                            claim_edges.project(doc(new), URL)[-1])
        for mapping in ('https://schema.org/author', {'@id': 'https://other.org/author', '@type': '@id'}):
            new['@context']['by'] = mapping
            with self.subTest(mapping=mapping), self.assertRaisesRegex(ValueError, 'Lost role'):
                preserve_roles(before, role_bindings(doc(new), URL), URL)

    def test_relative_ids_nested_context_and_reverse_relation(self):
        source = node(**{'@context': {'@base': 'https://example.org/edition/',
                                     'who': {'@reverse': 'https://schema.org/provider'}},
                         '@id': 'doctor', 'who': {'@id': 'treatment'}})
        self.assertIn(('ld', 'https://example.org/edition/treatment', 'provider',
                       'https://example.org/edition/doctor'), role_bindings(doc(source), URL))

    def test_active_documents_only_and_no_network_loader(self):
        inert = '<template><script type="application/ld+json">' + json.dumps(
            node(author={'@id': DOC})) + '</script></template>'
        self.assertFalse(role_bindings(doc(body=inert), URL))
        with patch('socket.getaddrinfo', side_effect=AssertionError('network lookup')):
            self.assertTrue(role_bindings(doc(node(creator={'@id': DOC})), URL))
            for ctx in ('https://example.org/remote', {'@import': 'file:///untrusted.jsonld'}):
                with self.subTest(ctx=ctx), self.assertRaises(ValueError):
                    role_bindings(doc(node(**{'@context': ctx})), URL)

    def test_page_identity_and_question_can_use_aliases(self):
        data = {'@context': ['https://schema.org', {'a': {'@id': 'schema:acceptedAnswer',
                                                         '@type': '@id'}}],
                '@graph': [{'@type': 'Question', '@id': '#q', 'a': '#a'},
                           {'@type': 'WebPage', '@id': '#p', 'url': URL}]}
        d = doc(data, body='<div itemscope itemid="#q"><link itemprop="acceptedAnswer" href="#a"></div>')
        self.assertIn(('ld', URL+'#p', 'pageURL', URL), role_bindings(d, URL))
        ld, md = answer_edges(d, URL)
        self.assertEqual(ld, md)
        self.assertEqual(ld, {(URL, URL+'#q', URL+'#a')})

    def test_scope_reuse_order_link_and_loss(self):
        markup = ('<main itemscope itemid="#webpage"><div itemscope itemid="#article" '
                  'itemref="credit date"></div><span itemscope itemid="#doctor" id="credit" '
                  'itemprop="author publisher"></span><time id="date"></time>'
                  '<div itemscope itemid="#answer"><link itemprop="author" href="#doctor"></div>'
                  '<template><link itemprop="author" href="#impostor"></template></main>')
        before = role_bindings(doc(body=markup), URL)
        self.assertEqual(before, {('md', URL+sub, prop, URL+'#doctor') for sub, props in (
            ('#webpage', ('author', 'publisher')), ('#article', ('author', 'publisher')),
            ('#answer', ('author',))) for prop in props})
        reordered = markup.replace('credit date', 'date credit')
        self.assertEqual(before, role_bindings(doc(body=reordered), URL))
        changed = role_bindings(doc(body=markup.replace('credit date', 'date')), URL)
        self.assertEqual({(t[1], t[2]) for t in before-changed},
                         {(URL+'#article', 'author'), (URL+'#article', 'publisher')})
        for variant in (markup.replace('credit date', 'ghost'), markup+'<div id="credit"></div>'):
            with self.assertRaises(ValueError):
                role_bindings(doc(body=variant), URL)

    def test_anonymous_clinical_attribution_and_disguised_type(self):
        for obj in (
            {'@type': 'Service', 'provider': {'@id': DOC}},
            {'@type': 'Offer', 'offeredBy': {'@id': DOC}},
            {'@id': DOC, 'hasCredential': {'@type': 'EducationalOccupationalCredential', 'name': 'X'}},
            {'@id': DOC, 'kind': 'MedicalClinic'},
        ):
            with self.subTest(obj=obj), self.assertRaises(ValueError):
                claim_edges.project(doc({'@context': ['https://schema.org', {'kind': '@type'}],
                                         **obj}), URL)

    def test_expansion_cannot_hide_or_invent_identity_fields(self):
        person = node(**{'@id': DOC, 'name': 'Alex', 'practicesAt': {'@id': '#office'},
                         'hasCredential': {'@id': '#credential'}})
        same = node(**{'@id': DOC, '@context': {'n': 'http://schema.org/name'}, 'n': 'Alex'})
        self.assertEqual(claim_edges.project(doc(person), URL),
                         claim_edges.project(doc(person, same), URL))
        for entity, key in ((DOC, 'name'), (DOC, 'url'), (DOC, 'jobTitle'),
                            ('#office', 'telephone'), ('#office', 'name'), ('#credential', 'name')):
            extra = {'@context': {'hidden': 'https://schema.org/' + key},
                     '@id': entity, 'hidden': 'https://example.org/unsupported'}
            with self.subTest(entity=entity, key=key), self.assertRaisesRegex(ValueError, key):
                claim_edges.project(doc(person, extra), URL)
        person['@context'] = ['https://schema.org', {'name': 'https://example.org/name'}]
        with self.assertRaisesRegex(ValueError, 'expanded name'):
            claim_edges.project(doc(person), URL)

    def test_anonymous_coauthors_are_scoped_per_document(self):
        def work(identity, name):
            return node(**{'@id': identity, 'author': {'@type': 'Person', 'name': name}})
        d = doc(work('#first', 'Alice'), work('#second', 'Bob'))
        facts = claim_edges.project(d, URL)[1]
        self.assertEqual(len(facts), 2)
        self.assertEqual({(s, json.loads(o)[0]) for _, s, k, o in facts if k == 'author.name'},
                         {(URL+'#first', 'Alice'), (URL+'#second', 'Bob')})

    def test_protected_identity_and_answer_paths(self):
        facts = claim_edges.project(doc(node(**{'@id': DOC, 'sameAs': {'@id': 'https://id.example/a'}}),
                                        node(**{'@type': 'Answer', 'about': {'@id': '#service'}})), URL)[1]
        self.assertIn(('ld', DOC, 'sameAs', 'https://id.example/a'), facts)
        self.assertIn(('ld', URL+'#story', 'about', URL+'#service'), facts)
