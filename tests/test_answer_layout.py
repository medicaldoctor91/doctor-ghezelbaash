"""Each approved answer stays available as a single complete reading."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import unittest
from urllib.parse import urlsplit

from lxml import html

from tools import answer_layout, microdata, pages, strict_json

ROOT = Path(__file__).resolve().parents[1] / "dist"


def repeated(node):
    """Recognize an immediate second rendering, with no fuzzy medical matching."""
    value = node.text_content()
    parts = []
    for sibling in node.itersiblings():
        if sibling.tag in {"link", "meta"}:
            continue
        if sibling.tag != "p":
            return False
        parts.append(sibling.text_content())
        text = " ".join(parts)
        if len(text) >= len(value):
            return text == value
    return False


class PublishedAnswers(unittest.TestCase):
    def test_office_link_remains_a_webpage_relationship(self):
        article = "chin-jawline-and-facial-contouring"
        key = "answer-body-filler-hip-dip-buttock-doctor-selection"
        office = "/dr-saeed-ghezelbash-aesthetic-clinic-kermanshah"
        page = pages.ORIGIN + "/" + article
        doc = pages.load_page(ROOT / (article + ".html"))
        ids = {el.get("id"): el for el in doc.xpath("//*[@id]")}
        self.assertIn(office, ids[key].xpath(".//a/@href"))
        owners = [scope.get("itemid") for scope in doc.xpath("//*[@itemscope]")
                  for prop, node in microdata.properties(scope, ids)
                  if prop == "relatedLink" and microdata.value(node, page) == pages.ORIGIN + office]
        self.assertEqual(owners, [page + "#webpage"])

    def test_approved_text_in_article_home_and_reader(self):
        home = pages.load_page(ROOT / "index.html")
        resource, = set(home.xpath('//meta[@name="guide-reader-resource"]/@content'))
        reader = html.document_fromstring(pages.local_json(ROOT, resource)["html"])
        facts = strict_json.loads((ROOT / "fact-map.json").read_bytes())["records"]
        articles = {}
        for fact in facts:
            path = urlsplit(fact["sourceUrl"]).path.strip("/")
            if path not in articles:
                articles[path] = pages.load_page(ROOT / (path + ".html"))
            key = "answer-" + fact["htmlId"]
            for name, doc in (("article", articles[path]), ("home", home), ("reader", reader)):
                with self.subTest(answer=key, page=name):
                    node, = doc.xpath('//*[@id=$key]', key=key)
                    self.assertEqual(node.text_content(), fact["answer"])
                    self.assertFalse(repeated(node))
                    paragraphs = node.xpath(".//p")
                    if paragraphs:
                        self.assertEqual(" ".join(p.text_content() for p in paragraphs), fact["answer"])
                        if name == "article":
                            for p in paragraphs:
                                digest = sha256(p.text_content().encode()).hexdigest()
                                self.assertEqual(p.get("id"), "passage-" + digest[:24])

    def test_only_complete_repetitions(self):
        def example(end):
            source = '<div><p>one two</p><p>one</p><p>' + end + '</p></div>'
            return html.fromstring(source)[0]
        self.assertTrue(repeated(example("two")))
        self.assertFalse(repeated(example("two plus a qualification")))


class ReviewedTransition(unittest.TestCase):
    def test_only_the_office_wrapper_is_accepted_in_the_four_historical_footers(self):
        layout = answer_layout
        office, label = layout.OFFICE_PATH, layout.OFFICE_LABEL
        home, physician = layout.HOME, pages.DOCTOR
        files = layout.ANSWER_FILES | {"index.html"}
        for file in sorted(files):
            page = home + file.removesuffix(".html") + "#webpage"
            body = (f'<main id="first"><p data-medical-trust="{page}">'
                    f'<span data-trust-property="author" data-entity-id="{physician}" '
                    f'itemscope itemid="{physician}" itemprop="author publisher">'
                    f'<a href="{home}" rel="author">دکتر سعید قزلباش</a></span>'
                    f'<span data-trust-property="reviewedBy" data-entity-id="{physician}" '
                    f'itemprop="reviewedBy" itemscope itemid="{physician}">'
                    f'بازبین پزشکی: <a href="{home}">دکتر سعید قزلباش</a></span></p></main>'
                    f'<footer class="site-footer"><address><strong>{label}</strong>، کرمانشاه '
                    '<a href="tel:12345">12345</a></address></footer>')
            old = html.document_fromstring(body)
            new = html.document_fromstring(body.replace(label, f'<a href="{office}">{label}</a>'))
            if file != "index.html":
                new.xpath('//*[@itemprop="reviewedBy"]/a')[0].set("href", layout.BIO_PATH)
            with self.assertRaises(ValueError):
                layout._check_original_navigation(old, new, file)
            if file in {"index.html", "chin-jawline-and-facial-contouring.html"}:
                with self.assertRaises(ValueError):
                    layout.check_navigation(old, new, file)
                continue
            snapshots = [html.tostring(doc) for doc in (old, new)]
            layout.check_navigation(old, new, file)
            self.assertEqual(snapshots, [html.tostring(doc) for doc in (old, new)])
            for fault, change in (
                    ("fragment", lambda d, a: a.set("href", office + "#other")),
                    ("foreign", lambda d, a: a.set("href", "https://example.org")),
                    ("duplicate", lambda d, a: a.addnext(deepcopy(a))),
                    ("style", lambda d, a: a.set("style", "display:none")),
                    ("parent", lambda d, a: a.getparent().set("hidden", "")),
                    ("phone", lambda d, a: d.find(".//address/a").set("href", "tel:123")),
                    ("rel", lambda d, a: d.find('.//a[@rel="author"]').attrib.pop("rel")),
                    ("author", lambda d, a: d.find('.//a[@rel="author"]').set("href", layout.BIO_PATH)),
                    ("review", lambda d, a: d.find('.//span[@itemprop="reviewedBy"]/a').set("href", home)),
                    ("label", lambda d, a: setattr(a, "text", "other")),
                    ("id", lambda d, a: d.find(".//main").set("id", "moved")),
                    ("extra", lambda d, a: d.find("body").append(deepcopy(a))),
                    ("position", lambda d, a: d.find(".//address").append(a)),
                    ("role", lambda d, a: a.set("itemprop", "url")),
                    ("tail", lambda d, a: setattr(a, "tail", " ")),
                    ("order", lambda d, a: d.find("body").insert(0, d.find(".//footer")))):
                bad = deepcopy(new)
                change(bad, bad.find(".//strong/a"))
                with self.subTest(file=file, fault=fault), self.assertRaises(ValueError):
                    layout.check_navigation(old, bad, file)

    def test_only_the_physician_review_link_can_move(self):
        home, physician = answer_layout.HOME, pages.DOCTOR
        path = "/saeed-ghezelbash-research-education-and-clinical-decisions"
        file = "article.html"
        markup = (f'<main id="first"><p data-medical-trust="{home}article#webpage">'
                  f'<a rel="author" href="{home}">دکتر سعید قزلباش</a>'
                  f'<span data-trust-property="reviewedBy" data-entity-id="{physician}" '
                  f'itemprop="reviewedBy" itemscope itemid="{physician}">'
                  f'بازبین پزشکی: <a href="{path}">دکتر سعید قزلباش</a>'
                  '<meta itemprop="name" content="سعید قزلباش"></span></p>'
                  '<p id="last"><a href="/visit">visit</a></p></main>')
        old = html.fromstring(markup.replace(path, home))
        check = answer_layout.check_navigation
        check(old, old, file)
        check(old, html.fromstring(markup), file)
        with self.assertRaises(ValueError):
            check(old, html.fromstring(markup), "index.html")
        for token, replacement in (
                (path, "/unrelated"), (path, path + "#fragment"),
                ("#saeed-ghezelbash", "#other"), ("article#webpage", "other#webpage"),
                ('rel="author" href="' + home, 'rel="author" href="' + path),
                ('href="/visit"', 'href="/other"'), ('id="last"', 'id="moved"'),
                ('<span ', '<span hidden '), ('<span ', '<span style="display:none" '),
                ('<a href=', '<a itemprop="url" href='), ('<a href=', '<a rel="author" href='),
                ('</span>', '<a>extra</a></span>'), ("بازبین پزشکی", "بازبین"),
                ('content="سعید قزلباش"', 'content="other"')):
            with self.subTest(token=token, replacement=replacement), self.assertRaises(ValueError):
                check(old, html.fromstring(markup.replace(token, replacement)), file)

    def test_workshop_exception_only_replaces_the_visible_time(self):
        body = (ROOT / answer_layout.BIOGRAPHY).read_text(encoding="utf-8")
        answer_layout.check_workshop(body, answer_layout.BIOGRAPHY, "2023-02-05", "۱۶ بهمن ۱۴۰۱")
        for source in (body.replace('datetime="2023-02-05"', 'datetime="2025-02-04"'),
                       body.replace("۱۶ بهمن ۱۴۰۱", "۱۷ بهمن ۱۴۰۱"),
                       body.replace("<article", "<article hidden", 1), body + body):
            self.assertNotEqual(source, body)
            with self.assertRaises(ValueError):
                answer_layout.check_workshop(source, answer_layout.BIOGRAPHY, "2023-02-05", "۱۶ بهمن ۱۴۰۱")
        before = answer_layout.WORKSHOP.format(answer_layout.PREVIOUS_DATE)
        after = answer_layout.WORKSHOP.format(answer_layout.CORRECTED_DATE)
        group = [answer_layout.DATE_EDIT]
        self.assertEqual(answer_layout.expected_text("A" + before + "B", group), "A" + after + "B")
        for ambiguous in ("", before * 2, before.replace("تهران", "کرمانشاه")):
            with self.assertRaises(ValueError):
                answer_layout.expected_text(ambiguous, group)

    def setUp(self):
        self.value = "A link B link"
        self.parts = ["A link", "B link"]
        ids = ["passage-" + sha256(part.encode()).hexdigest()[:24] for part in self.parts]
        self.record = dict(id="answer-example", textSha256=sha256(self.value.encode()).hexdigest(), passages=ids)
        start = '<h2 id="example">Question</h2>'
        attrs = 'id="answer-example" class="answer-projection"'
        self.old = html.fromstring(
            f'<main>{start}<p {attrs}>A <a href="/one">link</a> B link</p>'
            '<p>A link</p><p>B <a href="/two">link</a></p></main>')
        self.new = (f'<main>{start}<div {attrs}><p>A <a href="/one">link</a></p> '
                    '<p>B <a href="/two">link</a></p></div></main>')

    def test_exact_repair(self):
        self.assertEqual(answer_layout.pair(self.old, html.fromstring(self.new), self.record, True), self.parts)

    def test_reject_wrong_link_offset_hidden_text_missing_or_swapped_paragraphs(self):
        for before, after in [
                ('href="/one"', 'href="/bad"'), ('A <a href="/one">link</a>', 'A link'),
                ('A <a href="/one">link</a>', '<a href="/one">A</a> link'),
                ('<p>B', '<p hidden>B'), ('<p>B', '<p aria-hidden="true">B'),
                ('<p>B', '<p style="display:none">B'), ('</p> <p>B', ' B'),
                ('<p>B', '<p>A'), ('id="example"', 'id="moved"')]:
            with self.subTest(before=before, after=after), self.assertRaises(ValueError):
                answer_layout.pair(self.old, html.fromstring(self.new.replace(before, after)), self.record, True)

    def test_preserve_unrelated_text_exactly(self):
        for rendered, joiner in ((True, "\n\n"), (False, "")):
            original = self.value + joiner + joiner.join(self.parts)
            expected = joiner.join(self.parts) if rendered else self.value
            def read(text):
                return answer_layout.expected_text(text, [self.parts], rendered=rendered)

            self.assertEqual(read("x " + original + " !"), "x " + expected + " !")
            for changed in (original + original, self.value, original[:-1], original + "?"):
                with self.subTest(rendered=rendered, changed=changed):
                    if changed.endswith("?"):
                        self.assertEqual(read(changed), expected + "?")
                    else:
                        with self.assertRaises(ValueError):
                            read(changed)

    def test_unrelated_baseline_does_not_get_a_repair(self):
        self.assertEqual(answer_layout.comparisons(ROOT, ROOT), {})
