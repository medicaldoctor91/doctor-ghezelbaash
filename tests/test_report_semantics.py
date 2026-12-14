"""Full reports include relationships beyond the role protection policy."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lxml import html

from tools import pages, report_semantics

URL = pages.ORIGIN + '/'


def markup(*items, body=''):
    scripts = ''.join('<script type="application/ld+json">' + json.dumps(
        {'@context': 'https://schema.org', **item}) + '</script>' for item in items)
    return f'<html><head>{scripts}</head><body>{body}</body></html>'


class SemanticReport(TestCase):
    def test_blank_nodes_are_scoped_and_canonical(self):
        first = {'@id': '#s', 'about': {'@id': '_:a', 'name': 'first'}}
        other = {'@id': '#t', 'about': {'@id': '_:a', 'name': 'other'}}

        def read(*nodes):
            data, _ = report_semantics.snapshot(html.document_fromstring(markup(*nodes)), URL)
            return data['ld']

        rows = read(first, other)
        self.assertEqual(len(rows), 4)
        self.assertEqual(len({r.split(' ')[0] for r in rows if r.startswith('_:')}), 2)
        other['about']['@id'] = '_:renamed'
        self.assertEqual(rows, read(other, first))

    def test_all_predicates_including_text_and_unprotected_links(self):
        with TemporaryDirectory() as tmp, patch.object(pages, 'sitemap', return_value={URL}):
            base, head = (Path(tmp) / side for side in ('before', 'after'))
            for path in (base, head):
                path.mkdir()
                body = ('<article itemscope itemid="#article" itemtype="https://schema.org/Article">'
                        f'<span itemprop="description">{path.name}</span>'
                        '<a itemprop="mentions" href="#x">X</a></article>')
                article = {'@type': 'Article', '@id': '#article', 'dateModified': '2026-01-01',
                           'mentions': {'@id': '#' + path.name}}
                (path / 'index.html').write_text(markup(article, body=body))
            changes = report_semantics.report(base, head, inventory=True)
            row = changes['pages'][URL]
            self.assertEqual(row['ld']['counts'], dict(before=3, after=3, added=1, removed=1))
            self.assertIn('#after>', row['ld']['added'][0])
            self.assertEqual(row['md']['added'], [(URL+'#article', 'description', 'text', 'after')])
            self.assertIn((URL+'#article', 'mentions', 'IRI', URL+'#x'), row['md']['current'])
            self.assertTrue(row['articles'][0]['day_only_modified'])
            self.assertIn('datePublished', row['articles'][0]['absent'])
            self.assertEqual(report_semantics.report(base, head, summary=True),
                             {'totals': changes['totals']})
            (base / 'index.html').unlink()
            self.assertEqual(report_semantics.report(base, head)['pages'][URL]['route'], 'added')

    def test_same_html_under_different_context_pins(self):
        # An identical document can gain or lose an IRI on a context-only update.
        with TemporaryDirectory() as tmp, patch.object(pages, 'sitemap', return_value={URL}):
            base, head = (Path(tmp) / side / 'dist' for side in ('before', 'after'))
            for root in (base, head):
                root.mkdir(parents=True)
                (root / 'index.html').write_text(markup({'@id': '#story', 'url': URL}))
            pin = base.parent / 'tools' / 'contexts' / 'schema.org.jsonld'
            pin.parent.mkdir(parents=True)
            pin.write_text(json.dumps({'@context': {'url': {'@id': 'http://schema.org/url',
                                                            '@type': '@id'}}}))
            for _ in range(2):
                delta = report_semantics.report(base, head)['pages'][URL]['ld']
                self.assertEqual(delta['removed'], [f'<{URL}#story> <http://schema.org/url> <{URL}> .'])
                self.assertEqual(delta['added'], [f'<{URL}#story> <http://schema.org/url> "{URL}" .'])
