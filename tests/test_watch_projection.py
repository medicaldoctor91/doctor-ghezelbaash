"""Check all embedded players and the extra metadata of primary watch pages."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from urllib.parse import urljoin, urlsplit

from tests.video_checks import check_poster, edition_video
from tools import claim_edges, pages
from tools.relationships import HOME, refs

DIST = Path(__file__).resolve().parents[1] / 'dist'


class WatchPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.graph = pages.collect_nodes([json.loads((DIST / 'graph.jsonld').read_bytes())], HOME)
        cls.watch = {}
        cls.players = []
        for file in DIST.rglob('*.html'):
            url = pages.ORIGIN + pages.route(file.relative_to(DIST))
            doc = pages.load_page(file)
            if not doc.xpath('//video'):
                continue
            _, nodes = pages.collect_nodes(pages.active_documents(doc), url)
            for player in doc.xpath('//video'):
                cls.players.append((url, doc, nodes, player))
            for page_id, page in nodes.items():
                if url not in refs(page, 'url') or not any(t.endswith('Page') for t in pages.types(page)):
                    continue
                for video in refs(cls.graph.get(page_id, {}), 'mainEntity') | refs(page, 'mainEntity'):
                    if 'VideoObject' in pages.types(cls.graph.get(video, {})):
                        cls.watch[video] = (url, doc, nodes, page_id)

    def test_all_player_posters(self):
        for url, _, nodes, player in self.players:
            with self.subTest(page=url, player=player.get('id')):
                video = edition_video(player, url, self.graph)
                check_poster(player, url, nodes, video)
                for attr in ('poster', 'data-poster'):
                    wrong = deepcopy(player)
                    wrong.set(attr, '/unrelated.webp')
                    with self.assertRaisesRegex(ValueError, attr + ' does not match'):
                        check_poster(wrong, url, nodes, video)
                if video['@id'] in nodes:
                    wrong = {**nodes, video['@id']: {**nodes[video['@id']], 'thumbnailUrl': HOME}}
                    with self.assertRaisesRegex(ValueError, 'thumbnailUrl differs'):
                        check_poster(player, url, wrong, video)

    def check_player(self, video, url, doc, nodes, page_id):
        original, watch = self.graph[video], nodes[video]
        self.assertIn(video, refs(nodes[page_id], 'mainEntity'))
        self.assertIn('VideoObject', pages.types(watch))
        self.assertEqual(refs(watch, 'mainEntityOfPage'), {page_id})
        self.assertEqual(watch['inLanguage'], original['inLanguage'])
        player, = doc.xpath('//video')
        self.assertEqual(edition_video(player, url, self.graph)['@id'], video)
        self.assertEqual(refs(watch, 'thumbnailUrl'), refs(original, 'thumbnailUrl'))
        sources = {urljoin(url, e.get('src')): e.get('type').split(';')[0]
                   for e in player.xpath('.//source')}
        self.assertEqual(refs(watch, 'thumbnailUrl'), {urljoin(url, player.get('poster'))})
        self.assertEqual(refs(watch, 'contentUrl'), refs(original, 'contentUrl'))
        media = refs(original, 'encoding')
        self.assertEqual(refs(watch, 'encoding'), media)
        self.assertEqual(len(media), len(sources))
        for key in media:
            item = nodes[key]
            self.assertIn('MediaObject', pages.types(item))
            for field in ('contentUrl', 'encodingFormat', 'contentSize', 'bitrate', 'license'):
                self.assertEqual(refs(item, field), refs(self.graph[key], field))
            path, = refs(item, 'contentUrl')
            self.assertEqual(sources.get(path), item['encodingFormat'])
            size = (DIST / urlsplit(path).path.lstrip('/')).stat().st_size
            self.assertEqual(item['contentSize'], f'{size} bytes')
        tracks = {urljoin(url, t.get('src')): t.get('srclang') for t in
                  player.xpath('.//track[@kind="captions" or @kind="subtitles"]')}
        self.assertEqual(set(tracks), refs(original, 'caption'))
        self.assertEqual(set(tracks), refs(watch, 'caption'))
        self.assertFalse(player.xpath('.//track[contains(concat(" ",@itemprop," ")," caption ")]'))
        for key, lang in tracks.items():
            item = nodes[key]
            self.assertIn('MediaObject', pages.types(item))
            self.assertEqual(refs(item, 'contentUrl'), {key})
            self.assertEqual(item['inLanguage'], lang)
            self.assertEqual(item['encodingFormat'], 'text/vtt')
        parts = doc.xpath('//*[@data-video-transcript=$id]', id=player.get('id'))
        if 'transcript' in original:
            section, = parts
            self.assertEqual(section.get('lang'), watch['inLanguage'].split('-')[0])
            cues = section.xpath('.//a[@data-transcript-end]/span')
            self.assertTrue(cues)
            self.assertEqual(watch.get('transcript'), '\n'.join(e.text_content() for e in cues))
            self.assertEqual(watch['transcript'], original['transcript'])
        else:
            self.assertFalse(parts)
            self.assertNotIn('transcript', watch)
        self.assertTrue(player.xpath('.//track[@kind="chapters"]'))

    def test_primary_videos(self):
        expected = {key for key, item in self.graph.items()
                    if 'VideoObject' in pages.types(item) and refs(item, 'mainEntityOfPage')}
        self.assertTrue(expected)
        self.assertEqual(set(self.watch), expected)
        for video, (url, doc, nodes, page_id) in self.watch.items():
            with self.subTest(video=video):
                self.check_player(video, url, doc, nodes, page_id)
                triples = list(claim_edges.statements(doc, url))
                iris = {(s, claim_edges.schema_key(p), v) for s, p, k, v, _ in triples if k == 'IRI'}
                for prop in ('encoding', 'caption'):
                    for key in refs(self.graph[video], prop):
                        self.assertIn((video, prop, key), iris)
                        target, = refs(self.graph[key], 'contentUrl')
                        # Existing typed track nodes carry a string contentUrl under
                        # the pinned Schema.org context. Encodings use explicit IRIs.
                        self.assertEqual([(k, text) for s, p, k, _, text in triples if s == key
                                          and claim_edges.schema_key(p) == 'contentUrl'],
                                         [('IRI' if prop == 'encoding' else 'literal', target)])
                self.assertEqual([text for s, p, k, _, text in triples if s == video and
                                  claim_edges.schema_key(p) == 'transcript' and k == 'literal'],
                                 list(refs(self.graph[video], 'transcript')))

    def test_reject_cross_video_files_invented_speech_and_wrong_tracks(self):
        for video, (url, doc, nodes, page_id) in self.watch.items():
            self.check_player(video, url, doc, nodes, page_id)
            source = nodes[video]
            encoding = next(iter(refs(source, 'encoding')))
            other = next(k for k in self.watch if k != video)
            edits = [(video, 'encoding', []),
                     (encoding, 'contentUrl', self.graph[other]['contentUrl']),
                     (video, 'inLanguage', 'xx'),
                     (video, 'transcript', 'unsupported'),
                     (video, 'caption', [{'@id': url + '#wrong'}])]
            if 'نامفهوم' in source.get('transcript', ''):
                edits.append((video, 'transcript', source['transcript'].replace('نامفهوم', '')))
            for key, prop, value in edits:
                with self.subTest(video=video, field=prop):
                    bad = deepcopy(nodes)
                    bad[key][prop] = value
                    with self.assertRaises(AssertionError):
                        self.check_player(video, url, doc, bad, page_id)
