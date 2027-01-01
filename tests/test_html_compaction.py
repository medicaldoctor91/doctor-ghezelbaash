"""Conservative lexical shortening must preserve text and parsing boundaries."""
import json
from pathlib import Path
import unittest

from lxml import html

from tools.compact_home_html import compact


CASES = [
    '<main><p id="one">الف <strong>ب</strong></p><p>ج</p><h2>د</h2></main>',
    '<ul><li class="row">one</li><li>two</li></ul>',
    '<dl><dt>one</dt><dd>two</dd><dt>three</dt><dd>four</dd></dl>',
    '<table><tbody><tr><th scope="row">A</th><td>B</td><td>C</td></tr>'
    '<tr><th>D</th><td>E</td></tr></tbody></table>',
    '<div><a href="/alpha#part" title="two words" data-a="x=y">A</a>'
    '<input value="&quot;hi&quot;" aria-label="Go now"></div>',
]


def parsed(source):
    return html.tostring(html.document_fromstring(source), encoding='unicode', method='html')


class HtmlCompaction(unittest.TestCase):
    def test_block_boundaries_survive_extraction(self):
        for block in ('figure', 'nav', 'details', 'section', 'article', 'aside', 'footer'):
            source = f'<main><p>passage</p><{block}>next</{block}></main>'
            with self.subTest(block=block):
                candidate, _ = compact(source)
                self.assertEqual(parsed(candidate), parsed(source))

    def test_home_paragraphs_match_the_explicit_reader_markup(self):
        dist = Path(__file__).resolve().parents[1] / 'dist'
        home = (dist / 'index.html').read_text(encoding='utf-8')
        guide_url, = html.document_fromstring(home).xpath(
            '//meta[@name="guide-reader-resource"]/@content')
        self.assertRegex(guide_url, r'^/assets/guide\.[0-9a-f]{12}\.json$')
        guide = dist / guide_url[1:]
        reader = json.loads(guide.read_bytes())['html']

        def paragraphs(raw):
            doc = html.document_fromstring(raw)
            for node in doc.xpath('//script|//style|//template'):
                node.drop_tree()
            return [p.text_content() for p in doc.xpath(
                '//article[contains(concat(" ",normalize-space(@class)," "), " medical-guide ")]//p')]

        expected = paragraphs(reader)
        self.assertTrue(expected)
        actual = paragraphs(home)
        self.assertEqual(len(expected), len(actual))
        for index, (before, after) in enumerate(zip(expected, actual)):
            with self.subTest(paragraph=index):
                self.assertEqual(before, after)

    def test_allowed_omissions_and_quote_elision_preserve_parsed_content(self):
        for source in CASES:
            with self.subTest(source=source):
                candidate, edits = compact(source)
                self.assertLess(len(candidate), len(source))
                self.assertEqual(parsed(candidate), parsed(source))
                self.assertEqual(compact(candidate), (candidate, {}))

    def test_whitespace_comments_and_inline_boundaries_keep_end_tags(self):
        for between in (' ', '\n', '<!-- anchor -->', '<a>link</a>', '<span>x</span>'):
            source = '<div><p>x</p>' + between + '<p>y</p></div>'
            candidate, _ = compact(source)
            self.assertIn('</p>' + between, candidate)
            self.assertEqual(parsed(candidate), parsed(source))

    def test_quoted_values_and_solidus_are_not_reinterpreted(self):
        for value in ('two words', 'a=b', "a'b", 'a`b', 'a<b', 'a>b', ''):
            source = '<a title="' + value + '">x</a>'
            self.assertEqual(compact(source)[0], source)
        source = '<img src="/image"/><input value="yes" />'
        self.assertEqual(compact(source)[0], source)

    def test_raw_text_foreign_and_template_contents_remain_byte_exact(self):
        for tag in ('script', 'style', 'title', 'textarea', 'noscript', 'template',
                    'svg', 'math', 'xmp', 'iframe', 'noembed', 'noframes'):
            source = '<' + tag + '><p id="x">literal</p><p>text</p></' + tag + '>'
            self.assertEqual(compact(source)[0], source)
        nested = '<template><template><p>x</p><p>y</p></template><p>z</p><p>w</p></template>'
        self.assertEqual(compact(nested)[0], nested)

    def test_release_and_reader_source_hooks_remain_quoted(self):
        source = ('<html lang="fa"><head><meta name="guide-source-signature" content="hash">'
                  '<link href="/asset.css" rel="stylesheet"></head><body>'
                  '<article class="medical-guide" id="home"><div id="guide-search" '
                  'class="widget" data-content-route-map="/map.json"></div></article>'
                  '<script id="site-runtime" src="/runtime.js"></script></body></html>')
        self.assertEqual(compact(source)[0], source)


if __name__ == '__main__':
    unittest.main()
