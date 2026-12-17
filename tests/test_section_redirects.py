"""Check HTTP namespace, route ownership, canonical target and fragment together."""
from functools import lru_cache
from pathlib import Path
import re
import unittest
from urllib.parse import urlsplit

from tools import pages, strict_json

ROOT = Path(__file__).resolve().parents[1] / 'dist'


def matches(patterns, path):
    return any(path.startswith(p[:-1]) if p.endswith('*') else p == path for p in patterns)


def static_rules():
    text = (ROOT / '_redirects').read_text(encoding='utf-8')
    start = '# Former standalone pages with verified section destinations\n'
    end = '# End former standalone pages\n'
    before, block = text.split(start)
    block, after = block.split(end)
    return block, [line.split() for line in (before + block + after).splitlines()
                   if line.strip() and not line.lstrip().startswith('#')]


def section_rules():
    block, _ = static_rules()
    for line in block.splitlines():
        path, destination, code = line.split()
        yield path, destination, code, False
    code = (ROOT / '_worker.js').read_text(encoding='utf-8')
    data, = re.findall(r'const formerSections\s*=\s*(\{.*?\});', code, re.S)
    for path, target in strict_json.loads(data).items():
        yield path, target + '#' + path[1:], '301', True


class FormerSections(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.routes = strict_json.loads((ROOT / '_routes.json').read_bytes())
        cls.public = {urlsplit(url).path for url in pages.sitemap(ROOT)}
        cls.entities = {urlsplit(n['@id']).path for n in
                        strict_json.loads((ROOT / 'graph.jsonld').read_bytes())['@graph']
                        if n.get('@id', '').startswith(pages.ORIGIN + '/') and '#' not in n['@id']}

    @staticmethod
    @lru_cache(None)
    def target(page):
        path = ROOT / (page[1:] + '.html' if page != '/' else 'index.html')
        return pages.load_page(path)

    def check(self, source, destination, code, worker):
        self.assertRegex(source, r'^/[a-z0-9-]+$')
        self.assertNotIn(source, self.public | self.entities | {'/saeed-ghezelbash'})
        self.assertFalse((ROOT / source[1:]).exists())
        self.assertFalse((ROOT / (source[1:] + '.html')).exists())
        self.assertEqual(code, '301')
        self.assertEqual(matches(self.routes['include'], source) and
                         not matches(self.routes['exclude'], source), worker)
        page = urlsplit(destination).path
        self.assertIn(page, self.public)
        self.assertEqual(destination, page + '#' + source[1:])
        doc = self.target(page)
        self.assertEqual(doc.xpath('//link[@rel="canonical"]/@href'), [pages.ORIGIN + page])
        targets = doc.xpath('//*[@id=$name]', name=source[1:])
        self.assertEqual(len(targets), 1)
        self.assertIn(targets[0].tag, {'h1', 'h2', 'h3', 'h4', 'h5', 'h6'})
        self.assertTrue(targets[0].text_content().strip())
        self.assertFalse(targets[0].xpath('ancestor-or-self::*[@hidden or self::template or self::noscript]'))

    def test_deployment_and_targets(self):
        _, static = static_rules()
        # The payload currently uses only exact path entries.
        self.assertTrue(all(len(x) == 3 and not set('*:') & set(x[0]) for x in static))
        self.assertLessEqual(len(static), 2000)
        self.assertLessEqual(max(len(' '.join(r)) for r in static), 1000)
        self.assertLessEqual(len(self.routes['include']) + len(self.routes['exclude']), 100)
        sources = [row[0] for row in static]
        entries = list(section_rules())
        sources.extend(row[0] for row in entries if row[3])
        self.assertEqual(len(sources), len(set(sources)))
        self.assertNotIn('/saeed-ghezelbash', sources)
        self.assertFalse(set(sources) & self.public)
        self.assertEqual({worker for _, _, _, worker in entries}, {True, False})
        for row in entries:
            with self.subTest(path=row[0]):
                self.check(*row)
        routes = {source: dest for source, dest, _, _ in entries}
        # These sections still answer the original request after editorial
        # updates. Never substitute an old provider ID or contact channel.
        destinations = {
            '/submental-liposuction-vs-injectable-lipolysis':
                '/submental-liposuction-for-fat-dominant-fullness',
            '/mesobotox-vs-classic-botox': '/mesobotox-and-borderline-treatments',
            '/dr-saeed-ghezelbash-aesthetic-clinic-information-ckb-iq': '/aesthetic-guide-ckb-iq',
            '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah-heading':
                '/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah',
            '/physician-researcher-academic-identity-en': '/aesthetic-guide-en',
            '/which-non-surgical-aesthetic-treatments-are-available-en': '/aesthetic-guide-en',
        }
        for path, page in destinations.items():
            self.assertEqual(routes[path], page + '#' + path[1:])

    def test_wrong_fragment_host_collision_or_route_owner(self):
        source, dest, code, worker = next(section_rules())
        for row in [(source, dest + '-missing', code, worker),
                    (source, 'https://invalid.example' + dest, code, worker),
                    ('/saeed-ghezelbash', '/#saeed-ghezelbash', code, False),
                    ('/webpage', '/#webpage', code, False),
                    (source, dest, '302', worker), (source, dest, code, not worker)]:
            with self.subTest(row=row), self.assertRaises(AssertionError):
                self.check(*row)
