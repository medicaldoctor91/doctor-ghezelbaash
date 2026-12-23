"""Check all embedded players and the extra metadata of primary watch pages."""
from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
import unittest
from urllib.parse import urljoin, urlsplit

from tests.video_chapters import chapters, check_chapters, check_clips, check_end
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

    def test_chapter_tracks_lists_and_clips(self):
        for url, doc, nodes, player in self.players:
            with self.subTest(page=url, player=player.get('id')):
                video = edition_video(player, url, self.graph)
                cues, duration = check_chapters(DIST, doc, player, url, video, self.graph, nodes)
                start, end, title = cues[-1]
                with self.assertRaisesRegex(ValueError, 'millisecond precision'):
                    check_end(cues[:-1] + [(start, end - Fraction(1, 500), title)], duration)
                for other, (_, watch, _, _) in self.watch.items():
                    if other == video['@id']:
                        continue
                    swapped = deepcopy(player)
                    track, = swapped.xpath('.//track[@kind="chapters"]')
                    src, = watch.xpath('//video//track[@kind="chapters"]/@src')
                    track.set('src', src)
                    with self.subTest(other=other), self.assertRaisesRegex(ValueError, 'chapter track'):
                        check_chapters(DIST, doc, swapped, url, video, self.graph, nodes)
                for fault in ('title', 'link', 'time'):
                    changed = deepcopy(doc)
                    link = changed.get_element_by_id(player.get('id') + '-chapters').find('ol/li/a')
                    if fault == 'title':
                        link.find('span').text = 'Unrelated'
                    elif fault == 'link':
                        link.set('href', '/other?t=0')
                    else:
                        link.find('time').set('datetime', 'PT1S')
                    with self.subTest(fault=fault), self.assertRaisesRegex(ValueError, 'chapter'):
                        check_chapters(DIST, changed, player, url, video, self.graph, nodes)
                if refs(video, 'hasPart') and video['@id'] in nodes:
                    last = max(refs(video, 'hasPart'), key=lambda k: nodes[k]['startOffset'])
                    bad = {**nodes, last: {**nodes[last], 'endOffset': nodes[last]['endOffset'] + 1}}
                    with self.assertRaisesRegex(ValueError, 'Clip ends'):
                        check_clips(bad, video, cues, duration)

    def test_reject_chapter_gaps_overlaps_and_empty_ranges(self):
        for start, end in (('00:00.999', '00:02.000'), ('00:01.001', '00:02.000'),
                           ('00:01.000', '00:01.000')):
            with self.subTest(start=start), self.assertRaisesRegex(ValueError, 'Chapter ranges'):
                chapters(f'WEBVTT\n\n00:00.000 --> 00:01.000\nA\n\n{start} --> {end}\nB')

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

    def check_video_sharing(self, doc, video, url):
        """Indexable players, thumbnails and preview links must identify one work."""
        player, = doc.xpath('//video')
        source = self.graph[video]
        self.assertEqual(edition_video(player, url, self.graph)['@id'], video)
        poster, = refs(source, 'thumbnailUrl')
        mp4, = refs(source, 'contentUrl')
        expected = {
            'og:type': 'video.other', 'og:url': url, 'og:image': poster,
            'og:video': mp4, 'og:video:secure_url': mp4, 'og:video:type': 'video/mp4',
            'og:video:image': poster,
        }
        for axis in ('width', 'height'):
            key, = refs(source, axis)
            measure = self.graph[key]
            self.assertEqual(measure['unitText'], 'px')
            self.assertEqual(player.get(axis), str(measure['value']))
            expected['og:video:' + axis] = player.get(axis)
        for key, value in expected.items():
            tags = doc.xpath('//meta[@property=$key]', key=key)
            self.assertEqual(len(tags), 1, key)
            self.assertEqual(tags[0].getparent().tag, 'head', key)
            self.assertEqual(tags[0].get('content'), value, key)

    def test_sharing_metadata_matches_primary_video(self):
        for video, (url, doc, _, _) in self.watch.items():
            self.check_video_sharing(doc, video, url)
            other = next(k for k in self.watch if k != video)
            for prop, value in [
                ('og:type', 'article'), ('og:video', self.graph[other]['contentUrl']),
                ('og:video:secure_url', HOME), ('og:video:type', 'video/webm'),
                ('og:video:width', '0'), ('og:video:height', '0'),
                ('og:video:image', self.graph[other]['thumbnailUrl']),
                ('og:video', 'duplicate'), ('og:video', 'absent')
            ]:
                with self.subTest(video=video, prop=prop, value=value):
                    bad = deepcopy(doc)
                    tag, = bad.xpath('//head/meta[@property=$key]', key=prop)
                    if value == 'duplicate':
                        tag.addnext(deepcopy(tag))
                    elif value == 'absent':
                        tag.getparent().remove(tag)
                    else:
                        tag.set('content', value)
                    with self.assertRaises(AssertionError):
                        self.check_video_sharing(bad, video, url)
