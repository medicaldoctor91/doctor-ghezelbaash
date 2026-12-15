"""Bind a player to its scientific edition entry through the playable media."""
from collections import Counter
from urllib.parse import urljoin

from tools.pages import require, types
from tools.relationships import HOME, refs


def edition_video(player, url, graph):
    sources = Counter((urljoin(url, s.get('src')), s.get('type', '').partition(';')[0])
                      for s in player.xpath('.//source'))
    matches = [v for v in graph.values() if 'VideoObject' in types(v)
               and (v.get('contentUrl'), 'video/mp4') in sources]
    require(len(matches) == 1, f'{url}: cannot identify video from player sources')
    video, = matches
    files = [graph[key] for key in refs(video, 'encoding')]
    require(sources == Counter((item['contentUrl'], item['encodingFormat']) for item in files),
            f'{url}: player encodings disagree with {video["@id"]}')
    return video


def check_poster(player, url, nodes, video):
    image, = refs(video, 'thumbnailUrl')
    require(image.startswith(HOME), f'{url}: nonlocal edition poster')
    # Home only installs the actual poster on demand.
    for attr in ('data-poster', 'poster'):
        if attr == 'poster' and url == HOME and attr not in player.attrib:
            continue
        require(urljoin(url, player.get(attr)) == image,
                f'{url}: {attr} does not match the edition thumbnail for {video["@id"]}')
    if url != HOME or video['@id'] in nodes:
        local = nodes.get(video['@id'], {})
        require('VideoObject' in types(local), f'{url}: missing player VideoObject')
        for field in ('thumbnailUrl', 'url', 'contentUrl', 'about', 'creator', 'license'):
            require(refs(local, field) == refs(video, field),
                    f'{url}: {field} differs from edition video {video["@id"]}')
    return image
