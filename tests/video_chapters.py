"""Compare WebVTT with the player's own navigation, MP4 timeline and projected Clips."""
from fractions import Fraction
import re
from struct import unpack_from
from urllib.parse import urljoin

from tools.pages import literal, require, types
from tools.relationships import HOME, refs, values


def movie_duration(file):
    """Read the ISO BMFF movie header, skipping media by box length."""
    def box(stream, start, end, wanted):
        while start + 8 <= end:
            stream.seek(start)
            size, kind = unpack_from('>I4s', stream.read(8))
            if size == 1:
                size, = unpack_from('>Q', stream.read(8))
            elif size == 0:
                size = end - start
            require(stream.tell() <= start + size <= end, f'{file}: invalid MP4 box')
            if kind == wanted:
                return stream.tell(), start + size
            start += size
        raise ValueError(f'{file}: missing {wanted!r}')

    with file.open('rb') as stream:
        movie = box(stream, 0, file.stat().st_size, b'moov')
        start, end = box(stream, *movie, b'mvhd')
        header = stream.read(min(end - start, 32))
    require(header and header[0] in (0, 1), f'{file}: invalid movie header')
    # Version 1 uses 64-bit creation, modification and duration fields.
    scale, ticks = unpack_from('>IQ', header, 20) if header[0] else unpack_from('>II', header, 12)
    require(scale and ticks, f'{file}: invalid movie timescale or duration')
    return Fraction(ticks, scale)


def timestamp(value):
    match = re.fullmatch(r'(?:(\d{2,}):)?([0-5]\d):([0-5]\d)\.(\d{3})', value)
    require(match, f'Invalid WebVTT timestamp {value!r}')
    hours, minutes, seconds, ms = map(int, match.groups('0'))
    return hours * 3600 + minutes * 60 + seconds + Fraction(ms, 1000)


def chapters(text):
    """Read the site's plain-text chapter tracks with optional cue identifiers."""
    header, *blocks = re.split(r'\n[ \t]*\n+', text.rstrip())
    require(header == 'WEBVTT' and blocks, 'Expected WebVTT chapters')
    cues = []
    previous = 0
    for block in blocks:
        lines = block.splitlines()
        if '-->' not in lines[0]:
            lines = lines[1:]
        require(len(lines) >= 2, 'Expected chapter timing and title')
        start, end = map(timestamp, re.split(r'[ \t]+-->[ \t]+', lines[0]))
        require(start == previous and end > start, 'Chapter ranges must cover the timeline in order')
        cues.append((start, end, '\n'.join(lines[1:])))
        previous = end
    return cues


def seconds(value):
    match = re.fullmatch(r'PT(?:(\d+)H)?(?:(\d+)M)?(\d+(?:\.\d+)?)S', value)
    require(match, f'Invalid chapter duration {value!r}')
    hours, minutes, number = match.groups('0')
    return 3600 * int(hours) + 60 * int(minutes) + Fraction(number)


def check_end(cues, duration):
    require(abs(cues[-1][1] - duration) <= Fraction(1, 2000),
            'Chapter track end differs from movie duration at millisecond precision')


def check_clips(nodes, video, cues, duration):
    key = video['@id']
    local = nodes[key]
    # The site's VideoObject and last Clip use whole seconds. A VTT cue
    # instead ends at the movie's duration to the nearest millisecond.
    declared = local['duration']
    precision = len(declared.removesuffix('S').partition('.')[2])
    require(abs(seconds(declared) - duration) <= Fraction(1, 2 * 10**precision),
            f'{key}: VideoObject duration differs from movie')
    parts = refs(local, 'hasPart')
    require(parts == refs(video, 'hasPart') and len(parts) == len(list(values(local, 'hasPart'))),
            f'{key}: missing, duplicate or unrelated chapter links')
    attached = {k for k, item in nodes.items()
                if 'Clip' in types(item) and key in refs(item, 'isPartOf')}
    require(parts == attached, f'{key}: inconsistent Clip membership')
    if not parts:  # The Kurdish testimonial has chapters without any Clip claims.
        return
    clips = sorted((nodes[k] for k in parts), key=lambda c: c['startOffset'])
    require(len(clips) == len(cues), f'{key}: different Clip and cue counts')
    for clip, (start, end, title) in zip(clips, cues):
        require(refs(clip, 'isPartOf') == {key} and literal(clip['name']) == title
                and clip['startOffset'] == start and clip['url'] == f'{video["url"]}?t={start}',
                f'{key}: Clip does not match chapter {title}')
        offset = clip['endOffset']
        precision = len(str(offset).partition('.')[2])
        expected_end = duration if clip is clips[-1] else end
        tolerance = Fraction(1, 2 * 10**precision) if clip is clips[-1] else 0
        require(offset > start and abs(Fraction(str(offset)) - expected_end) <= tolerance,
                f'{key}: Clip ends at the wrong offset')


def check_chapters(root, doc, player, url, video, graph, nodes):
    def local_file(src):
        absolute = urljoin(url, src)
        require(absolute.startswith(HOME), f'{url}: expected local video resource')
        path = (root / absolute.removeprefix(HOME)).resolve()
        require(path.is_relative_to(root), f'{url}: video resource outside dist')
        return path

    track, = player.xpath('.//track[@kind="chapters"]')
    cues = chapters(local_file(track.attrib['src']).read_text(encoding='utf-8-sig'))
    reference = player.attrib['id'] + '-chapters'
    require(reference in player.get('aria-describedby', '').split(), f'{url}: detached chapter list')
    section, = doc.xpath('//*[@id=$id]', id=reference)
    entries = section.xpath('./ol/li')
    require(len(cues) == len(entries), f'{url}: chapter track and list have different lengths')
    for entry, (start, _, title) in zip(entries, cues):
        link, = entry.xpath('./a')
        clock, = link.xpath('./time')
        label, = link.xpath('./span')
        require(label.text_content() == title, f'{url}: chapter track title differs from list')
        require(start.denominator == 1 and seconds(clock.attrib['datetime']) == start
                and clock.text_content() == '%02d:%02d' % divmod(int(start), 60)
                and urljoin(url, link.attrib['href']) == f'{video["url"]}?t={start}',
                f'{url}: wrong chapter time or destination for {title}')
    duration = movie_duration(local_file(video['contentUrl']))
    check_end(cues, duration)
    check_clips(graph, video, cues, duration)
    if url != HOME or video['@id'] in nodes:
        check_clips(nodes, video, cues, duration)
    return cues, duration
