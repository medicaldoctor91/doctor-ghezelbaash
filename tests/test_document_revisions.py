"""Publication dates, navigable directions, and synchronized speech tracks."""
from copy import deepcopy
from datetime import datetime
from fractions import Fraction
import json
from pathlib import Path
import unittest
from urllib.parse import urlsplit

from lxml import etree, html

from tests.video_chapters import movie_duration, seconds, timestamp
from tools import page_revisions as revisions, pages
from tools.relationships import HOME, refs


ROOT = Path(__file__).resolve().parents[1] / "dist"
PLAYER = revisions.WATCH[:-5]
VIDEO = HOME + "video-kurdish-patient-experience"
GUIDE = "aesthetic-guide-ckb-iq.html"


def projection(doc, url):
    return pages.collect_nodes(pages.active_documents(doc), url)[1]


class DocumentRevisions(unittest.TestCase):
    def test_page_modification_times(self):
        _, graph = pages.collect_nodes([json.loads((ROOT / "graph.jsonld").read_bytes())], HOME)
        modifications = {}
        for entry in etree.parse(ROOT / "sitemap.xml").getroot():
            url, = entry.findall(pages.SITEMAP + "loc")
            last, = entry.findall(pages.SITEMAP + "lastmod")
            key = HOME + "webpage" if url.text == HOME else url.text + "#webpage"
            file = (urlsplit(url.text).path.strip("/") or "index") + ".html"
            doc = pages.load_page(ROOT / file)
            local = projection(doc, url.text)
            self.assertEqual(refs(local[key], "dateModified"), {last.text}, file)
            self.assertEqual(refs(graph[key], "dateModified"), {last.text}, key)
            instant = datetime.fromisoformat(last.text.replace("Z", "+00:00"))
            if "T" in last.text:
                self.assertIsNotNone(instant.tzinfo)
            modifications[key] = last.text
            times = doc.xpath('//body//*[@data-trust-property="dateModified"]/time')
            if times:
                time, = times
                self.assertEqual(time.text, time.attrib["datetime"])
                self.assertEqual(time.text, last.text)
        self.assertEqual(len(modifications), len(pages.sitemap(ROOT)))
        evidence = json.loads((ROOT / "evidence-snapshot.json").read_bytes())["evidence"]
        for item in evidence:
            if item["id"] in modifications:
                self.assertEqual(item["dateModified"], modifications[item["id"]])

    def test_origin_byline_remains_accessible_outside_the_disclosure(self):
        name = "historical-patient-origin-summary"
        doc = pages.load_page(ROOT / (name + ".html"))
        article, = doc.xpath("//main/article")
        toggle, = article.xpath("./details/summary")
        heading, = article.xpath(".//h1")
        author, = article.xpath('.//a[@rel="author"]')
        self.assertEqual(author.get("href"), HOME)
        self.assertFalse(author.xpath("ancestor::details"))
        self.assertFalse(toggle.xpath(".//a | .//button"))
        self.assertTrue(heading.get("id") and heading.text_content().strip())
        self.assertEqual(toggle.get("aria-labelledby"), heading.get("id"))
        self.assertIn("open", toggle.getparent().attrib)
        self.assertEqual(article.xpath('.//*[@itemprop="mainEntity"]/@itemid'), [HOME + name])

    def test_clinic_routes_and_license_scope(self):
        doc = pages.load_page(ROOT / revisions.OFFICE)
        guide = revisions.visible(doc, '//article//p[@id=$id]', id=revisions.PASSAGE)
        self.assertNotIn("در بخش‌های چندزبانه همین صفحه", guide.text_content())
        self.assertEqual(guide.xpath("./a/@href"), [
            "/aesthetic-guide-ar-iq", "/aesthetic-guide-en", "/aesthetic-guide-ckb-iq"])
        anchor = revisions.visible(doc, '//*[@id="media-license"]/p/a[@href="/media-license"]')
        self.assertEqual(anchor.text, "تصاویر فضای داخلی و پذیرش کلینیک")
        self.assertEqual(len(anchor.getparent().xpath('./a[@rel and contains(@rel,"license")]')), 1)
        for href in guide.xpath("./a/@href") + [anchor.get("href")]:
            target = pages.load_page(ROOT / (href[1:] + ".html"))
            self.assertEqual(target.xpath('//link[@rel="canonical"]/@href'), [pages.ORIGIN + href])

    def test_allow_only_the_reviewed_time(self):
        def example(day):
            return html.document_fromstring(
                '<div data-medical-trust="' + HOME + 'test#webpage">'
                '<span data-trust-property="dateModified">Updated: <time itemprop="dateModified" '
                f'datetime="{day}">{day}</time></span></div>')

        old, new = "2021-02-03", "2021-03-04T12:13:14Z"
        before, after = example(old), example(new)
        def check():
            return revisions.timestamp(before, after, "test.html", old, new)
        edit = check()
        self.assertEqual(edit.apply("a" + old + "b", False, False), "a" + new + "b")
        for ambiguous in ("", old + old):
            with self.assertRaises(ValueError):
                edit.apply(ambiguous, True, False)
        for source in (before, after):
            for bad in ('hidden=""', 'style="display:none"', 'aria-hidden="true"'):
                key, value = bad.split("=")
                source.set(key, value.strip('"'))
                with self.assertRaises(ValueError):
                    check()
                del source.attrib[key]
        after.xpath("//span")[0].text = "Reviewed: "
        with self.assertRaises(ValueError):
            check()
        after = example(new)
        after.xpath("//time")[0].set("datetime", old)
        with self.assertRaises(ValueError):
            check()

    def test_reader_requires_the_embedded_signature(self):
        good, stale = {"sourceSignature": "a" * 64}, {"sourceSignature": "b" * 64}
        def doc(stamp):
            return html.document_fromstring(
                '<meta name="guide-source-signature" content="' + stamp["sourceSignature"] + '">')
        args = [doc(good), good, doc(good), good, good]
        pages.check_reader_signatures(*args)
        for index in range(len(args)):
            broken = args.copy()
            broken[index] = doc(stale) if index in (0, 2) else stale
            with self.subTest(index=index), self.assertRaises(ValueError):
                pages.check_reader_signatures(*broken)


class KurdishCaptions(unittest.TestCase):
    def check_cues(self, text, section, duration):
        header, *blocks = text.strip().split("\n\n")
        self.assertEqual(header, "WEBVTT")
        links = section.xpath('./ol/li/a[@data-transcript-end]')
        self.assertTrue(links)
        self.assertEqual(len(blocks), len(links))
        last = 0
        words = []
        for block, link in zip(blocks, links):
            cue = block.splitlines()
            if "-->" not in cue[0]:
                cue.pop(0)
            start, end = map(timestamp, cue[0].split(" --> "))
            self.assertTrue(last <= start < end <= duration)
            clock, = link.xpath("./time")
            self.assertEqual(seconds(clock.get("datetime")), start)
            self.assertEqual(Fraction(link.get("data-transcript-end")), end)
            path, query = link.get("href").split("?t=")
            self.assertEqual(path, "/" + PLAYER)
            self.assertEqual(Fraction(query), start)
            speech, = link.xpath("./span/text()")
            self.assertEqual(speech, " ".join(cue[1:]))
            words.append(speech)
            last = end
        return "\n".join(words)

    def test_delivery_and_transcription(self):
        watch = pages.load_page(ROOT / revisions.WATCH)
        primary = projection(watch, HOME + PLAYER)[VIDEO]
        self.assertEqual(watch.xpath('//figure[@itemid=$id]/meta[@itemprop="name"]/@lang',
                                    id=VIDEO), [primary["inLanguage"]])
        home = pages.load_page(ROOT / "index.html")
        resource, = home.xpath('//meta[@name="guide-reader-resource"]/@content')
        reader = html.document_fromstring(pages.local_json(ROOT, resource)["html"])
        guide = pages.load_page(ROOT / GUIDE)
        for doc in (watch, guide, home, reader):
            player, = doc.xpath("//video[@id=$id]", id=PLAYER)
            chapters, = player.xpath('.//track[@kind="chapters"]')
            track, = player.xpath('.//track[@kind="captions" and @srclang="ckb-IQ"]')
            self.assertEqual(player.xpath(".//track[@default]"), [chapters])
            self.assertEqual(refs(primary, "caption"), {pages.ORIGIN + track.get("src")})
        guide_nodes = projection(guide, HOME + GUIDE[:-5])
        self.assertEqual(refs(guide_nodes[VIDEO], "caption"), refs(primary, "caption"))
        section, = watch.xpath('//*[@data-video-transcript=$id]', id=PLAYER)
        text = (ROOT / track.get("src").lstrip("/")).read_text(encoding="utf-8")
        movie, = player.xpath('.//source[contains(@type,"video/mp4")]/@src')
        duration = movie_duration(ROOT / movie.lstrip("/"))
        self.assertEqual(self.check_cues(text, section, duration), primary["transcript"])
        for bad in ("end", "href", "speech"):
            other = deepcopy(section)
            first = other.xpath(".//a")[0]
            if bad == "end":
                first.set("data-transcript-end", "0")
            elif bad == "href":
                first.set("href", "/wrong?t=0")
            else:
                first.find("span").text = "Unsupported quote"
            with self.subTest(bad=bad), self.assertRaises(AssertionError):
                self.check_cues(text, other, duration)


class TimedSpeech(unittest.TestCase):
    """Closed speech cues at an exact seek must never display the preceding line."""

    def check_track(self, data, links, player, duration, *, translated=False):
        header, *blocks = data.rstrip().split("\n\n")
        self.assertEqual(header, "WEBVTT")
        self.assertTrue(links)
        self.assertEqual(len(blocks), len(links))
        for i, (block, row) in enumerate(zip(blocks, links)):
            lines = block.splitlines()
            if "-->" not in lines[0]:
                lines.pop(0)
            start, end = map(timestamp, lines[0].split(" --> "))
            clock, = row.xpath("./time/@datetime")
            self.assertEqual(start, seconds(clock))
            path, instant = row.get("href").split("?t=")
            self.assertEqual(path, "/" + player)
            self.assertEqual(start, Fraction(instant))
            stop = Fraction(row.get("data-transcript-end"))
            self.assertTrue(0 <= start < end <= stop <= duration)
            if i + 1 < len(links):
                following = seconds(links[i + 1].find("time").get("datetime"))
                self.assertLessEqual(stop, following)
                # Reader uses [start, stop). Chromium also activates a VTT cue
                # at its end. Use the preceding VTT tick only for a shared edge.
                if stop == following:
                    stop -= Fraction(1, 1000)
            self.assertEqual(end, stop)
            speech = " ".join(lines[1:])
            self.assertTrue(speech.strip())
            if not translated:
                self.assertEqual(speech, row.find("span").text_content())

    def test_speech_tracks_and_reader_windows(self):
        home = pages.load_page(ROOT / "index.html")
        resource, = home.xpath('//meta[@name="guide-reader-resource"]/@content')
        reader = html.document_fromstring(pages.local_json(ROOT, resource)["html"])
        transcripts = reader.xpath('//*[@data-video-transcript]')
        self.assertTrue(transcripts)
        for section in transcripts:
            player = section.get("data-video-transcript")
            watch = pages.load_page(ROOT / (player + ".html"))
            video, = watch.xpath('//video[@id=$key]', key=player)
            movie, = video.xpath('.//source[contains(@type,"video/mp4")]/@src')
            duration = movie_duration(ROOT / movie.lstrip("/"))
            transcript, = watch.xpath('//*[@data-video-transcript=$key]', key=player)
            captions, = video.xpath('.//track[@kind="captions"]')
            for track in [captions, *video.xpath('.//track[@kind="subtitles"]')]:
                src = track.get("src")
                text = (ROOT / src.lstrip("/")).read_text(encoding="utf-8")
                for label, where in (("watch", transcript), ("reader", section)):
                    rows = where.xpath('./ol/li/a[@data-transcript-end]')
                    with self.subTest(track=src, page=label):
                        self.check_track(text, rows, player, duration, translated=track is not captions)

    def test_rejects_collision_drift_and_early_cutoff(self):
        links = html.fromstring("""
            <ol><li><a data-transcript-end="1" href="/test?t=0">
            <time datetime="PT0S"></time><span>A</span></a></li>
            <li><a data-transcript-end="2" href="/test?t=1">
            <time datetime="PT1S"></time><span>B</span></a></li></ol>""").xpath("//a")
        sample = "WEBVTT\n\n00:00.000 --> 00:00.999\nA\n\n00:01.000 --> 00:02.000\nB"
        self.check_track(sample, links, "test", 2)
        for old, new in [("00.999", "01.000"), ("00.999", "01.001"),
                         ("00.999", "00.998"), ("01.000", "01.001"),
                         ("02.000", "01.999"), ("A", "B")]:
            with self.subTest(replacement=new), self.assertRaises(AssertionError):
                self.check_track(sample.replace(old, new), links, "test", 2)
