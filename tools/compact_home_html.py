"""Apply conservative lexical compaction to conforming HTML, never its text.

Only optional end tags immediately followed by a permitted start tag and legal
attribute quote pairs are removed. Whitespace, comments, metadata/script hooks,
raw text, foreign content and attribute values are retained. The HTML Standard
requires conforming content models for optional-tag omission:
https://html.spec.whatwg.org/multipage/syntax.html#optional-tags

This is an authoring aid, not a build step or a DOM-equivalence certificate. A
changed page still needs native-browser DOM/range comparison and normal checks.
It writes only an explicitly named candidate; CI never rewrites dist.
"""
import argparse
from collections import Counter
from dataclasses import dataclass
from html.parser import HTMLParser
import json
from pathlib import Path
import re


FOLLOWING = {
    # Use the intersection with libxml's HTML parser. In particular, dropping
    # </p> before nav, figure or details captures the next block as prose.
    'p': frozenset('address blockquote div dl fieldset form h1 h2 h3 h4 h5 h6 '
                   'hr menu ol p pre table ul'.split()),
    'li': frozenset({'li'}),
    'dt': frozenset({'dt', 'dd'}),
    'dd': frozenset({'dt', 'dd'}),
    'td': frozenset({'td', 'th'}),
    'th': frozenset({'td', 'th'}),
    'tr': frozenset({'tr'}),
}
PROTECTED = frozenset('script style title textarea noscript template svg math xmp '
                      'iframe noembed noframes plaintext'.split())
NESTED_PROTECTED = frozenset({'template', 'svg', 'math'})
# Keep the quote-based release/Reader adapters' source hooks stable as well as
# the parsed DOM. Other values are unchanged; only legal quote pairs disappear.
HOOK_TAGS = frozenset({'html', 'meta', 'link', 'article'})
ATTRIBUTE = re.compile(r'''(\s[^\s=/>]+\s*=\s*)(["'])(.*?)\2''', re.S)
FORBIDDEN_UNQUOTED = re.compile(r'''[\s"'`=<>\x00]''')


@dataclass(frozen=True)
class Tag:
    kind: str
    name: str
    start: int
    end: int
    raw: str
    preserve_quotes: bool = False


class Tags(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=False)
        self.source = source
        self.lines = [0] + [m.end() for m in re.finditer('\n', source)]
        self.tags = []
        self.protected = None
        self.depth = 0

    def position(self):
        line, column = self.getpos()
        return self.lines[line - 1] + column

    def handle_starttag(self, name, attrs):
        if self.protected:
            if name == self.protected and name in NESTED_PROTECTED:
                self.depth += 1
            return
        if name in PROTECTED:
            self.protected, self.depth = name, 1
            return
        raw = self.get_starttag_text()
        start = self.position()
        preserve = name in HOOK_TAGS or (dict(attrs).get('id') or '').startswith('guide-')
        self.tags.append(Tag('start', name, start, start + len(raw), raw, preserve))

    def handle_startendtag(self, name, attrs):
        if self.protected or name in PROTECTED:
            return
        raw = self.get_starttag_text()
        start = self.position()
        # Unquoting the last value before '/>' can absorb its solidus into the
        # value. Retain all quotes on this uncommon form instead of guessing.
        self.tags.append(Tag('start', name, start, start + len(raw), raw, True))

    def handle_endtag(self, name):
        if self.protected:
            if name == self.protected:
                self.depth -= 1
                if not self.depth:
                    self.protected = None
            return
        start = self.position()
        end = self.source.index('>', start) + 1
        self.tags.append(Tag('end', name, start, end, self.source[start:end]))


def compact(source):
    """Return (candidate HTML, measured edits), preserving every text byte."""
    parser = Tags(source)
    parser.feed(source)
    parser.close()
    edits, counts = [], Counter()
    for index, tag in enumerate(parser.tags):
        if tag.kind == 'end' and index + 1 < len(parser.tags):
            following = parser.tags[index + 1]
            # Even whitespace or a comment in this gap would change its parent
            # when the end tag is omitted, so require exact adjacency.
            if (tag.end == following.start and following.kind == 'start'
                    and following.name in FOLLOWING.get(tag.name, ())):
                edits.append((tag.start, tag.end, ''))
                counts['end_tag_' + tag.name] += 1
        elif tag.kind == 'start' and not tag.preserve_quotes:
            def unquote(match):
                value = match[3]
                if value and not FORBIDDEN_UNQUOTED.search(value):
                    counts['attribute_quote_pairs'] += 1
                    return match[1] + value
                return match[0]
            candidate = ATTRIBUTE.sub(unquote, tag.raw)
            if candidate != tag.raw:
                edits.append((tag.start, tag.end, candidate))
    chunks, at = [], 0
    for start, end, replacement in edits:
        if start < at:
            raise ValueError('Overlapping lexical edits')
        chunks.extend((source[at:start], replacement))
        at = end
    chunks.append(source[at:])
    result = ''.join(chunks)
    return result, dict(counts)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('source', type=Path)
    cli.add_argument('--output', type=Path, required=True)
    args = cli.parse_args()
    if args.source.resolve() == args.output.resolve():
        cli.error('Choose a separate output candidate; inspect it before installation')
    original = args.source.read_text(encoding='utf8')
    candidate, changes = compact(original)
    args.output.write_text(candidate, encoding='utf8')
    print(json.dumps({'before_bytes': len(original.encode()),
                      'after_bytes': len(candidate.encode()),
                      'saved_bytes': len(original.encode()) - len(candidate.encode()),
                      'changes': changes}, indent=2))
