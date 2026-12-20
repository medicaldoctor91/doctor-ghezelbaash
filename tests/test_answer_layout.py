"""Each approved answer stays available as a single complete reading."""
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
