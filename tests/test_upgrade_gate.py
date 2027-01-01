"""Exercise checks with valid and invalid examples without modifying the payload."""
from unittest import TestCase
from lxml import html
from tools import pages
from tools.check_upgrade import check_bytes, preserve_search, answer_edges


class UpgradeChecks(TestCase):
    def test_budget_and_header_allowance(self):
        self.assertEqual(check_bytes('/demo', 1_950_000, 0), 0)
        self.assertEqual(check_bytes('/demo', 1_940_000, 60_000), 0)
        for size, headers in ((1_950_001, 0), (1_940_001, 60_000), (1, -1)):
            with self.subTest(size=size), self.assertRaises(ValueError):
                check_bytes('/demo', size, headers)

    def test_html_budget_includes_the_entire_response_header_block(self):
        for headers in (0, 1634, 4096, 50_000, 64_000):
            body = 2_000_000 - headers
            self.assertEqual(check_bytes('index.html', body, headers), 0)
            with self.assertRaisesRegex(ValueError, 'Body budget'):
                check_bytes('index.html', body + 1, headers)
        with self.assertRaisesRegex(ValueError, 'Invalid header'):
            check_bytes('index.html', 1, -1)
        with self.assertRaisesRegex(ValueError, 'Invalid header'):
            check_bytes('index.html', 1, 2_000_000)
        with self.assertRaisesRegex(ValueError, 'Body budget'):
            check_bytes('graph.jsonld', 1_950_001, 4096)

    def test_search_result_identity(self):
        existing = dict(a=('first', '/a'), b=('second', '/b'))
        preserve_search(existing, dict(b=existing['b'], a=existing['a'], c=('fresh','/c')))
        for changed in (dict(a=existing['a']), dict(existing, b=('second', '/a'))):
            with self.assertRaisesRegex(ValueError, 'search results'):
                preserve_search(existing, changed)

    def test_repeated_keys_are_not_split_nodes(self):
        def scripts(s):
            return pages.active_documents(html.document_fromstring(
                ''.join('<script type="application/ld+json">'+v+'</script>' for v in s)))
        self.assertEqual(len(scripts(['{"@id":"#a"}','{"@id":"#a","name":"a"}'])), 2)
        for value in ['{"@context":null,"@context":{}}', '{"inner":{"id":1,"id":1}}', '{"n":NaN}']:
            with self.subTest(v=value), self.assertRaises(ValueError):
                scripts([value])

    def test_same_count_different_answers(self):
        url = 'https://example.org/a'
        doc = html.document_fromstring('''
          <script type="application/ld+json">
          {"@context":"https://schema.org","@id":"#q","@type":"Question","acceptedAnswer":{"@id":"#a"}}
          </script>
          <main itemscope itemid="#q"><span itemprop="acceptedAnswer" itemscope itemid="#a"></span></main>
        ''')
        ld, md = answer_edges(doc, url)
        self.assertTrue(ld)
        self.assertEqual(ld, md)
        doc.xpath('//span')[0].set('itemid','#other')
        ld, md = answer_edges(doc, url)
        self.assertNotEqual(ld, md)
