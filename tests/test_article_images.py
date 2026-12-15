"""Existing educational posters used as direct article images on the same topic."""
from copy import deepcopy
from pathlib import Path
import unittest
from urllib.parse import urljoin, urlsplit

from lxml import etree

from tools import claim_edges, pages
from tools.relationships import HOME, refs

DIST = Path(__file__).resolve().parents[1] / 'dist'


def xmp(data):
    """Read the embedded WebP rights packet without network access."""
    if data[:4] != b'RIFF' or data[8:12] != b'WEBP':
        raise ValueError('Expected WebP')
    i = 12
    while i + 8 <= len(data):
        size = int.from_bytes(data[i + 4:i + 8], 'little')
        if data[i:i + 4] == b'XMP ':
            return etree.fromstring(data[i + 8:i + 8 + size],
                                    parser=etree.XMLParser(resolve_entities=False, no_network=True))
        i += 8 + size + size % 2
    raise ValueError('Missing embedded rights')


class ArticleImages(unittest.TestCase):
    def check_image(self, doc, url):
        _, named = pages.collect_nodes(pages.active_documents(doc), url)
        key = url + '#article'
        article = named[key]
        video, = refs(article, 'video')
        movie = named[video]
        poster, = doc.xpath('//video/@poster')
        image = urljoin(url, poster)
        self.assertEqual(refs(movie, 'thumbnailUrl'), {image})
        self.assertIn('VideoObject', pages.types(movie))
        self.assertTrue(any('MedicalProcedure' in pages.types(named.get(t, {}))
                            for t in refs(movie, 'about') & refs(article, 'about')))
        self.assertEqual([(k, v) for s, p, k, v, _ in claim_edges.statements(doc, url)
                          if s == key and claim_edges.schema_key(p) == 'image'], [('IRI', image)])
        self.assertTrue(image.startswith(HOME))
        meta = xmp((DIST / urlsplit(image).path.lstrip('/')).read_bytes())
        license_uri, = meta.xpath('//*[local-name()="LicenseID"]/text()')
        self.assertEqual(license_uri, 'https://creativecommons.org/licenses/by/4.0/')
        self.assertEqual(refs(movie, 'license'), {license_uri})
        credit, = meta.xpath('//*[local-name()="Credit"]/text()')
        self.assertTrue(credit and credit in meta.xpath('string(//*[local-name()="UsageTerms"])'))

    def test_matched_procedures_and_credit(self):
        for slug in ('subcision-for-tethered-acne-scars', 'jalupro-and-profhilo'):
            with self.subTest(slug=slug):
                doc = pages.load_page(DIST / (slug + '.html'))
                self.check_image(doc, HOME + slug)
                wrong = deepcopy(doc)
                wrong.xpath('//video')[0].set('poster', '/unrelated.webp')
                with self.assertRaises(AssertionError):
                    self.check_image(wrong, HOME + slug)
                with self.assertRaises(ValueError):
                    xmp(b'RIFF0000WEBP')

    def test_testimonial_is_not_the_general_guide_image(self):
        url = HOME + 'aesthetic-guide-ckb-iq'
        doc = pages.load_page(DIST / 'aesthetic-guide-ckb-iq.html')
        _, named = pages.collect_nodes(pages.active_documents(doc), url)
        article = named[url + '#article']
        poster, = doc.xpath('//video/@poster')
        self.assertNotIn(urljoin(url, poster), refs(article, 'image'))
