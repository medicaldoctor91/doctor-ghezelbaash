"""Compare reviewed transitions on the old side only.

A repair needs an existing complete answer, immediately followed by its exact
constituent paragraphs. Check the reviewer destination and the four office
links separately from this consolidation. The historical inputs are never
requirements on a later base.
The date correction is bound to the exact previous paragraph and its time element.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from lxml import html

if __package__:
    from . import page_revisions, strict_json
else:
    import page_revisions, strict_json


REVIEW = Path(__file__).resolve().parents[1] / "tests/fixtures/answer-consolidations.json"
BIOGRAPHY = "saeed-ghezelbash-research-education-and-clinical-decisions.html"
WORKSHOP = "ورکشاپ پیشرفته لیفت نخ در {} در تهران و برای متخصصان زیبایی از سراسر ایران برگزار شد."
PREVIOUS_DATE = "۱۶ بهمن ۱۴۰۳"
CORRECTED_DATE = "۱۶ بهمن ۱۴۰۱"
DATE_EDIT = object()
HOME = "https://www.ghezelbaash.ir/"
PHYSICIAN = HOME + "#saeed-ghezelbash"
BIO_PATH = "/" + BIOGRAPHY.removesuffix(".html")
OFFICE_PATH = "/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah"
OFFICE_LABEL = "کلینیک زیبایی دکتر سعید قزلباش"
FOOTER_TRANSITION = {
    "mesobotox-and-borderline-treatments.html",
    "aesthetic-treatment-comparison.html",
    "botox-for-jaw-neck-body-and-hyperhidrosis.html",
    "botox-mechanism-indications-and-limitations.html",
}
ANSWER_FILES = FOOTER_TRANSITION | {"chin-jawline-and-facial-contouring.html"}
FOOTER = '//body/footer[contains(concat(" ", normalize-space(@class), " "), " site-footer ")]'
HIDDEN = ('ancestor-or-self::*[@hidden or @inert or @aria-hidden="true" or @style '
          'or self::noscript or self::template]')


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


def check_workshop(source, file, day, label):
    """Keep the original passage anchor, wording and visible time element together."""
    if file == "index.html":
        # The guide uses unquoted ISO dates and optional paragraph end tags.
        sentence = WORKSHOP.format(f'<time datetime={day}>{label}</time>')
        fragment = f"<p>{sentence}<p>"
    else:
        sentence = WORKSHOP.format(f'<time datetime="{day}">{label}</time>')
        fragment = f'<p id="passage-7439fbb6013dc2894c7243a5">{sentence}</p>'
    require(source.count(fragment) == 1, "Unexpected workshop paragraph")
    node, = html.document_fromstring(source).xpath('//article//time[@datetime=$day]', day=day)
    require(not node.xpath('ancestor-or-self::*[@hidden or @inert or @aria-hidden="true"'
                           ' or self::template or self::noscript]'), "Hidden workshop date")


def _check_original_navigation(old, new, file):
    """Keep ordered IDs and every href, except the reviewed byline transition."""
    message = f"Changed anchors or links in {file}"
    require(old.xpath("//@id") == new.xpath("//@id"), message)
    expected, actual = old.xpath("//a/@href"), new.xpath("//a/@href")
    if expected == actual:
        return
    require(file != "index.html", message)
    credit = ('//*[@data-medical-trust=$page]/span[@data-trust-property="reviewedBy" '
              'and @itemprop="reviewedBy" and @itemscope and @itemid=$doctor '
              'and @data-entity-id=$doctor]')
    indices, credits = [], []
    for doc, href in ((old, HOME), (new, BIO_PATH)):
        scopes = doc.xpath(credit, page=HOME + file.removesuffix(".html") + "#webpage",
                           doctor=PHYSICIAN)
        require(len(scopes) == 1, message)
        links = scopes[0].xpath(".//a")
        require(len(links) == 1 and links[0].getparent() is scopes[0], message)
        link = links[0]
        require(link.attrib == {"href": href} and len(link) == 0 and
                link.text == "دکتر سعید قزلباش" and not link.xpath(
                    "ancestor-or-self::*[@hidden or @inert or @aria-hidden or @style "
                    "or self::template or self::noscript]"), message)
        indices.append(doc.xpath("//a[@href]").index(link))
        credits.append(scopes[0])
    require(indices[0] == indices[1], message)
    expected[indices[0]] = BIO_PATH
    require(expected == actual, message)
    # Compare the complete credit, including metadata and the review label.
    original = deepcopy(credits[0])
    original.find("a").set("href", BIO_PATH)
    require(html.tostring(original, with_tail=False) == html.tostring(credits[1], with_tail=False),
            message)


def check_navigation(old, new, file):
    """Validate the bylines and remove only the proven office wrapper from a copy."""
    if file not in ANSWER_FILES:
        return _check_original_navigation(old, new, file)
    message = f"Unexpected attribution or office link in {file}"

    def one(root, path, **params):
        hits = root.xpath(path, **params)
        require(len(hits) == 1, message)
        return hits[0]

    def markup(node):
        return html.tostring(node, with_tail=False)

    def byline(root, role):
        scope = one(root, '//*[@data-medical-trust=$page]/span[@data-trust-property=$role '
                    'and @itemscope and @data-entity-id=$p and @itemid=$p]',
                    page=HOME + file.removesuffix(".html") + "#webpage", role=role, p=PHYSICIAN)
        link = one(scope, ".//a")
        require(link.getparent() is scope and role in scope.get("itemprop", "").split()
                and not link.xpath(HIDDEN), message)
        return link

    author = byline(new, "author")
    require(markup(byline(old, "author")) == markup(author) and author.get("rel") == "author"
            and author.get("href") == HOME, message)
    review = byline(new, "reviewedBy")
    require(review.attrib == {"href": BIO_PATH} and
            review.getparent().get("itemprop") == "reviewedBy", message)
    if file not in FOOTER_TRANSITION:
        return _check_original_navigation(old, new, file)

    candidate = deepcopy(new)
    before, after = one(old, FOOTER), one(candidate, FOOTER)
    plain, wrapped = (one(footer, "./address/strong") for footer in (before, after))
    require(not len(plain) and plain.text == OFFICE_LABEL and not wrapped.xpath(HIDDEN), message)
    anchor = one(wrapped, "./a")
    require(len(wrapped) == 1 and not wrapped.text and not anchor.tail and not len(anchor)
            and anchor.text == OFFICE_LABEL and anchor.attrib == {"href": OFFICE_PATH}, message)
    phone = one(before, './address/a[starts-with(@href,"tel:")]')
    require(candidate.xpath("//a[@href]").index(anchor) == old.xpath("//a[@href]").index(phone),
            message)
    wrapped.remove(anchor)
    wrapped.text = OFFICE_LABEL
    require(markup(before) == markup(after), message)
    _check_original_navigation(old, candidate, file)


def comparisons(previous, current):
    """Return proven source paragraphs for this transition only."""
    if not previous or not (previous / "index.html").is_file():
        return {}
    review = strict_json.loads(REVIEW.read_bytes())
    digest = sha256((previous / "index.html").read_bytes()).hexdigest()
    revisions = page_revisions.changes(previous, current)
    if digest not in review["previousHomes"]:
        return revisions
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
        check_navigation(old, new, file)
        result[file] = [pair(old, new, row, file == "index.html") for row in records]
    require(not result or result.keys() == groups.keys(), "Incomplete answer consolidation")
    # Check the workshop correction independently of the page revision times.
    for file in ("index.html", BIOGRAPHY):
        old = (previous / file).read_text(encoding="utf-8")
        new = (current / file).read_text(encoding="utf-8")
        if CORRECTED_DATE in new:
            if file == BIOGRAPHY:
                require(sha256(old.encode("utf-8")).hexdigest() in review["previousBiographies"],
                        "Unreviewed source biography")
            check_workshop(old, file, "2025-02-04", PREVIOUS_DATE)
            check_workshop(new, file, "2023-02-05", CORRECTED_DATE)
            result.setdefault(file, []).append(DATE_EDIT)
    require(sum(DATE_EDIT in group for group in result.values()) in (0, 2),
            "Incomplete workshop date correction")
    for file, edits in revisions.items():
        result.setdefault(file, []).extend(edits)
    return result


def expected_text(before, groups, *, rendered=False, offscreen=False):
    """Retain every character outside the verified adjacent pairs, including whitespace."""
    for parts in groups:
        if isinstance(parts, page_revisions.Edit):
            before = parts.apply(before, rendered, offscreen)
            continue
        if parts is DATE_EDIT:
            old = WORKSHOP.format(PREVIOUS_DATE)
            if rendered and offscreen and old not in before:
                # The mandatory full-page pass will check offscreen content.
                continue
            require(before.count(old) == 1, "Missing or ambiguous workshop date")
            before = before.replace(old, WORKSHOP.format(CORRECTED_DATE), 1)
            continue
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
