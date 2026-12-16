"""Existing educational posters used as direct article images on the same topic."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from urllib.parse import urljoin, urlsplit

from lxml import etree

from tests.video_checks import check_poster, edition_video
from tools import claim_edges, pages
from tools.relationships import DOCTOR, HOME, labels, refs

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
    @classmethod
    def setUpClass(cls):
        _, cls.graph = pages.collect_nodes([json.loads((DIST / 'graph.jsonld').read_bytes())], HOME)

    def check_rights(self, meta, video):
        def field(name):
            element, = meta.iterfind('.//' + name)
            return ' '.join(''.join(element.itertext()).split())

        license_uri = field('{http://ns.useplus.org/ldf/xmp/1.0/}LicenseID')
        self.assertEqual(license_uri, 'https://creativecommons.org/licenses/by/4.0/')
        self.assertEqual(refs(video, 'license'), {license_uri})
        self.assertEqual(refs(video, 'creator'), {DOCTOR})
        self.assertEqual(field('{http://iptc.org/std/Iptc4xmpCore/1.0/xmlns/}CiUrlWork'), DOCTOR)
        creator = field('{http://purl.org/dc/elements/1.1/}creator')
        self.assertIn((creator, 'en'), labels(self.graph[DOCTOR], 'name'))
        credit = field('{http://ns.adobe.com/photoshop/1.0/}Credit')
        self.assertIn(creator, credit)
        self.assertIn(credit, field('{http://ns.adobe.com/xap/1.0/rights/}UsageTerms'))

    def test_edition_poster_credits(self):
        for video in self.graph.values():
            if 'VideoObject' not in pages.types(video):
                continue
            with self.subTest(video=video['@id']):
                poster, = refs(video, 'thumbnailUrl')
                meta = xmp((DIST / urlsplit(poster).path.lstrip('/')).read_bytes())
                self.check_rights(meta, video)
                for field in ('creator', 'Credit', 'LicenseID'):
                    wrong = deepcopy(meta)
                    item, = wrong.xpath('//*[local-name()=$field]', field=field)
                    item.clear()
                    item.text = 'Unrelated'
                    with self.subTest(field=field), self.assertRaises(AssertionError):
                        self.check_rights(wrong, video)

    def check_image(self, doc, url):
        _, named = pages.collect_nodes(pages.active_documents(doc), url)
        key = url + '#article'
        article = named[key]
        player, = doc.xpath('//video')
        movie = edition_video(player, url, self.graph)
        self.assertEqual(refs(article, 'video'), {movie['@id']})
        image = check_poster(player, url, named, movie)
        topics = refs(movie, 'about') & refs(article, 'about') & refs(self.graph[key], 'about')
        self.assertTrue(any('MedicalProcedure' in pages.types(named.get(t, {}))
                            and 'MedicalProcedure' in pages.types(self.graph[t]) for t in topics))
        self.assertEqual([(k, v) for s, p, k, v, _ in claim_edges.statements(doc, url)
                          if s == key and claim_edges.schema_key(p) == 'image'], [('IRI', image)])
        self.assertEqual(refs(self.graph[key], 'video'), {movie['@id']})
        self.assertEqual(refs(self.graph[key], 'image'), {image})
        self.check_rights(xmp((DIST / urlsplit(image).path.lstrip('/')).read_bytes()), movie)

    def test_matched_procedures_and_credit(self):
        for slug in ('subcision-for-tethered-acne-scars', 'jalupro-and-profhilo'):
            with self.subTest(slug=slug):
                doc = pages.load_page(DIST / (slug + '.html'))
                self.check_image(doc, HOME + slug)
                wrong = deepcopy(doc)
                wrong.xpath('//video')[0].set('poster', '/unrelated.webp')
                with self.assertRaisesRegex(ValueError, 'poster does not match'):
                    self.check_image(wrong, HOME + slug)
                # Change both HTML fields and both JSON-LD images to another
                # valid licensed poster, leaving the playable media untouched.
                poster, = doc.xpath('//video/@poster')
                other = next(urlsplit(v['thumbnailUrl']).path for v in self.graph.values()
                             if 'VideoObject' in pages.types(v) and v['thumbnailUrl'] != urljoin(HOME, poster))
                wrong = deepcopy(doc)
                player, = wrong.xpath('//video')
                for attr in ('poster', 'data-poster'):
                    player.set(attr, other)
                for script in wrong.xpath('//script[@type="application/ld+json"]'):
                    script.text = script.text.replace(poster, other)
                _, altered = pages.collect_nodes(pages.active_documents(wrong), HOME + slug)
                article = altered[HOME + slug + '#article']
                video, = refs(article, 'video')
                self.assertEqual(refs(article, 'image'), {urljoin(HOME, other)})
                self.assertEqual(refs(altered[video], 'thumbnailUrl'), {urljoin(HOME, other)})
                with self.assertRaisesRegex(ValueError, 'poster does not match'):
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
        movie = edition_video(doc.xpath('//video')[0], url, self.graph)
        self.assertEqual(refs(article, 'video'), {movie['@id']})
        edition = self.graph[article['@id']]
        self.assertEqual(refs(edition, 'video'), {movie['@id']})
        self.assertNotIn(urljoin(url, poster), refs(edition, 'image'))
