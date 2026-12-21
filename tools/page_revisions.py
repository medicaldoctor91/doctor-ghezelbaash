"""Exact visible changes for two reviewed inputs, never a general date exemption."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from lxml import html

if __package__:
    from . import strict_json
else:
    import strict_json


RECEIPT = Path(__file__).resolve().parents[1] / "tests/fixtures/page-revisions.json"
OFFICE = "dr-saeed-ghezelbash-aesthetic-clinic-kermanshah.html"
WATCH = "video-saeed-ghezelbash-kurdish-patient-review.html"
PASSAGE = "passage-9cf3242983e5d65efce55ad0"
HIDDEN = ('ancestor-or-self::*[@hidden or @inert or @aria-hidden="true" or @style '
          'or self::template or self::noscript]')


@dataclass(frozen=True)
class Edit:
    before: str
    after: str
    lines: tuple = ()

    def apply(self, text, rendered, offscreen):
        # A complete second pass is mandatory for content-visibility:auto.
        if rendered and offscreen and self.before not in text:
            return text
        if text.count(self.before) != 1:
            raise ValueError(f"Ambiguous or missing revision {self.before!r}")
        separator = "\n" if rendered else ""
        return text.replace(self.before, separator.join((self.after, *self.lines)), 1)


def visible(doc, selector, **variables):
    nodes = doc.xpath(selector, **variables)
    if len(nodes) != 1 or nodes[0].xpath(HIDDEN):
        raise ValueError(f"Expected one visible revision target {selector}")
    return nodes[0]


def timestamp(old, new, file, before, after):
    """Bind the literal and machine value to the same trust row and keep its label."""
    def markup(doc, value):
        time = visible(doc, '//body//*[@data-medical-trust=$page]'
                       '/span[@data-trust-property="dateModified"]/time[@itemprop="dateModified"]',
                       page="https://www.ghezelbaash.ir/" + file[:-5] + "#webpage")
        if len(time) or time.text != value or time.get("datetime") != value:
            raise ValueError(f"Incorrect revision time on {file}")
        return html.tostring(time.getparent(), encoding="unicode", with_tail=False)

    source = markup(old, before)
    if source.count(before) != 2 or source.replace(before, after) != markup(new, after):
        raise ValueError(f"Revision markup changed on {file}")
    return Edit(before, after)


def clinic(old, new):
    edit = Edit("در بخش‌های چندزبانه همین صفحه", "در راهنماهای چندزبانهٔ سایت")
    a, b = (visible(d, '//article//p[@id=$id]', id=PASSAGE).text_content() for d in (old, new))
    if edit.apply(a, False, False) != b:
        raise ValueError("Unexpected change to the multilingual directions")
    return edit


def transcript(old, new, digest):
    """Bind text, times and hrefs to the new disclosure after the original chapters."""
    marker = "جمع‌بندی گفت‌وگو"
    last = '//*[@id=$id]/ol/li[last()]/a/span'
    for doc in (old, new):
        end = visible(doc, last, id=WATCH[:-5] + "-chapters")
        if end.text != marker:
            raise ValueError("Changed final chapter")
    chapters = visible(new, '//details[@id=$id]', id=WATCH[:-5] + "-chapters")
    node = visible(new, '//*[@data-video-transcript]')
    if (old.xpath('//*[@data-video-transcript]') or node.getprevious() is not chapters
            or sha256(html.tostring(node, encoding="utf-8", with_tail=False)).hexdigest() != digest):
        raise ValueError("Unexpected transcript or placement")
    return Edit(marker, marker, tuple(node.itertext()))


def changes(previous, current):
    if not previous or not (previous / "index.html").is_file():
        return {}
    home_hash = sha256((previous / "index.html").read_bytes()).hexdigest()
    receipt = strict_json.loads(RECEIPT.read_bytes())
    if home_hash not in receipt["previousHomes"] or not (current / WATCH).is_file():
        return {}
    if b".captions.ckb.vtt" not in (current / WATCH).read_bytes():
        return {}

    def pair(file):
        return [html.document_fromstring((root / file).read_text(encoding="utf-8"))
                for root in (previous, current)]

    edits = {}
    for record in receipt["dates"]:
        for file in record["pages"]:
            if file in edits:
                raise ValueError(f"Duplicate page revision on {file}")
            edits[file] = [timestamp(*pair(file), file, record["before"], record["after"])]
    edits[OFFICE].append(clinic(*pair(OFFICE)))
    edits[WATCH] = [transcript(*pair(WATCH), receipt["transcriptSHA256"])]
    return edits
