"""CC REL names must come from explicit reuse terms on the specific image."""
from copy import deepcopy
from pathlib import Path
import unittest
from urllib.parse import urlsplit

from lxml import etree

from tools import pages, strict_json
from tools.relationships import DOCTOR, HOME, labels, refs

DIST = Path(__file__).resolve().parents[1] / 'dist'
CC = 'http://creativecommons.org/ns#'
BY = 'https://creativecommons.org/licenses/by/4.0/'


def packet(data):
    start, end = b'<x:xmpmeta', b'</x:xmpmeta>'
    if data.count(start) != 1 or data.count(end) != 1:
        raise ValueError('Expected one XMP packet')
    return etree.fromstring(data[data.index(start):data.index(end) + len(end)],
                            parser=etree.XMLParser(no_network=True, resolve_entities=False))


def label(image, metadata, physician):
    def field(key):
        element, = metadata.iterfind('.//' + key)
        return ' '.join(''.join(element.itertext()).split())

    credit = field('{http://ns.adobe.com/photoshop/1.0/}Credit')
    terms = field('{http://ns.adobe.com/xap/1.0/rights/}UsageTerms')
    author = field('{http://purl.org/dc/elements/1.1/}creator')
    # Creator contact, copyright notice and license page are separate facts.
    if (credit and terms == f'CC BY 4.0; attribution required: {credit}.'
            and field('{http://ns.useplus.org/ldf/xmp/1.0/}LicenseID') == BY
            and field('{http://iptc.org/std/Iptc4xmpCore/1.0/xmlns/}CiUrlWork') == DOCTOR
            and refs(image, 'license') == {BY}
            and (author, 'en') in labels(physician, 'name') and author in credit
            and refs(image, 'creator') == refs(image, 'copyrightHolder') == {DOCTOR}
            and refs(image, 'creditText') == {credit}):
        return credit
    return None


class ReuseCredit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = strict_json.loads((DIST / 'graph.jsonld').read_bytes())
        _, cls.graph = pages.collect_nodes([data], HOME)
        cls.doctor = cls.graph[DOCTOR]

    def test_named_image_credit(self):
        seen = set()
        for key, n in self.graph.items():
            if 'ImageObject' not in pages.types(n):
                continue
            url, = refs(n, 'contentUrl')
            if not url.startswith(HOME + 'media/'):
                continue
            with self.subTest(subject=key):
                meta = packet((DIST / urlsplit(url).path[1:]).read_bytes())
                value = label(n, meta, self.doctor)
                if value:
                    seen.add(key)
                self.assertEqual(n.get('cc:attributionName'), value)
                self.assertNotIn('cc:attributionURL', n)
        self.assertIn(HOME + 'image-ghezelbaash-clinic-interior', seen)
        self.assertIn(HOME + 'image-saeed-ghezelbash-portrait-master', seen)
        for path in ('graph.jsonld', 'graph.compact.jsonld'):
            data = strict_json.loads((DIST / path).read_bytes())
            self.assertEqual(data['@context']['cc'], CC)
            _, graph = pages.collect_nodes([data], HOME)
            self.assertEqual({k: n['cc:attributionName'] for k, n in graph.items()
                              if 'cc:attributionName' in n},
                             {k: self.graph[k]['creditText'] for k in seen})

    def test_mismatched_or_missing_terms_do_not_authorize_a_label(self):
        n = self.graph[HOME + 'image-ghezelbaash-clinic-interior']
        meta = packet((DIST / urlsplit(n['contentUrl']).path[1:]).read_bytes())
        self.assertTrue(label(n, meta, self.doctor))
        for prop in ('creator', 'copyrightHolder', 'creditText', 'license'):
            with self.subTest(prop=prop):
                self.assertIsNone(label({**n, prop: 'Other'}, meta, self.doctor))
        for field in ('UsageTerms', 'Credit', 'CiUrlWork', 'LicenseID', 'creator'):
            altered = deepcopy(meta)
            el, = altered.xpath('//*[local-name()=$field]', field=field)
            el.clear()
            el.text = 'Other'
            with self.subTest(field=field):
                self.assertIsNone(label(n, altered, self.doctor))
        with self.assertRaises(ValueError):
            packet(b'no rights packet')
