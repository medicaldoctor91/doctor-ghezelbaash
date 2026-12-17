"""Account for the reviewed change from two renderings to one on the old side only.

A repair needs an existing complete answer, immediately followed by its exact
constituent paragraphs. Unrelated edits, including link changes, stay visible
to the comparators. The historical inputs are never requirements on a later base.
"""
from hashlib import sha256
from pathlib import Path

from lxml import html

if __package__:
    from . import strict_json
else:
    import strict_json


REVIEW = Path(__file__).resolve().parents[1] / "tests/fixtures/answer-consolidations.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def link_spans(node):
    """Count text characters, including repeated occurrences of the same phrase."""
    result = []
    offset = 0
    for text in node.xpath(".//text()"):
        parent = text.getparent()
        if not text.is_tail and parent.tag == "a":
            result.append((offset, str(text), parent.get("href")))
        offset += len(text)
    require(len(result) == len(node.xpath(".//a")), "Unaccounted answer link")
    return result


def pair(old, new, record, home):
    key = record["id"]
    left, right = old.get_element_by_id(key), new.get_element_by_id(key)
    require(left.tag == "p" and right.tag == "div" and
            left.get("class") == right.get("class") == "answer-projection", "Unexpected answer layout")
    for node in (left, right):
        heading = node.getprevious()
        require(heading is not None and heading.get("id") == key.removeprefix("answer-"),
                "Answer lost its question")
    answer = left.text_content()
    require(sha256(answer.encode()).hexdigest() == record["textSha256"] and
            right.text_content() == answer, "Answer text changed")
    if not home:
        for node in (left, right):
            text, = node.xpath('.//*[@itemprop="acceptedAnswer"]/*[@itemprop="text"]')
            require(text.text_content() == answer, "Answer Microdata text changed")
    ids = record["passages"]
    passages = right.xpath(".//p")
    require(len(passages) == len(ids) >= 2, "Missing answer paragraphs")
    require(not right.xpath(
        'descendant-or-self::*[@hidden or @style or @inert or @aria-hidden or self::template or self::noscript]'),
        "Concealed answer")
    parts, expected = [], link_spans(left)
    following = left
    offset = 0
    for key, now in zip(ids, passages):
        following = following.getnext()
        require(following is not None and following.tag == "p", "Missing original paragraph")
        value = following.text_content()
        require(value == now.text_content() and key == "passage-" + sha256(value.encode()).hexdigest()[:24],
                "Passage changed")
        require(following.get("id") == now.get("id") == (None if home else key),
                "Passage anchor changed")
        expected.extend((start + offset, label, href) for start, label, href in link_spans(following))
        parts.append(value)
        offset += len(value) + 1
    require(" ".join(parts) == answer, "Paragraphs differ from original answer")
    require(sorted(expected) == link_spans(right), "Link text, position or destination changed")
    return parts


def comparisons(previous, current):
    """Return proven source paragraphs for this transition only."""
    if not previous or not (previous / "index.html").is_file():
        return {}
    review = strict_json.loads(REVIEW.read_bytes())
    if sha256((previous / "index.html").read_bytes()).hexdigest() not in review["previousHomes"]:
        return {}
    groups = {}
    for record in review["repairs"]:
        for file in (record["page"], "index.html"):
            groups.setdefault(file, []).append(record)
    result = {}
    for file, records in groups.items():
        old, new = (html.document_fromstring((root / file).read_text(encoding="utf-8"))
                    for root in (previous, current))
        if not any(new.xpath('//div[@id=$id]', id=row["id"]) for row in records):
            continue
        for selector in ("//@id", "//a/@href"):
            require(old.xpath(selector) == new.xpath(selector), f"Changed anchors or links in {file}")
        result[file] = [pair(old, new, row, file == "index.html") for row in records]
    require(not result or result.keys() == groups.keys(), "Incomplete answer consolidation")
    return result


def expected_text(before, groups, *, rendered=False, offscreen=False):
    """Retain every character outside the verified adjacent pairs, including whitespace."""
    for parts in groups:
        complete = " ".join(parts)
        paragraphs = ("\n\n" if rendered else "").join(parts)
        if rendered and offscreen and complete not in before and paragraphs not in before:
            # content-visibility:auto can exclude a whole chunk in the viewport pass.
            # The full-page pass must find each pair.
            continue
        original = complete + ("\n\n" if rendered else "") + paragraphs
        require(before.count(original) == 1, "Missing or ambiguous adjacent answer copy")
        before = before.replace(original, paragraphs if rendered else complete, 1)
    return before
