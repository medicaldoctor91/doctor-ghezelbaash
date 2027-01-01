"""Read the educational outline independently of the service card and the full guide."""
from pathlib import Path
import unittest

from lxml import html

from tools import pages


DIST = Path(__file__).resolve().parents[1] / "dist"


def article(slug):
    doc = pages.load_page(DIST / (slug + ".html"))
    body, = doc.xpath("//main//article[contains(concat(' ', normalize-space(@class), ' '), ' medical-guide ')]")
    return body


class ClinicalArticleSections(unittest.TestCase):
    def test_risks_are_a_peer_of_contraindications(self):
        body = article("submental-liposuction-for-fat-dominant-fullness")
        previous = body.get_element_by_id("submental-liposuction-contraindications")
        risks = body.get_element_by_id("passage-aed40327e4e85b192951b69a")
        self.assertEqual((previous.tag, risks.tag), ("h2", "h2"))
        self.assertIn("عوارض", risks.text_content())
        first_risk = body.get_element_by_id("passage-2a627e25a9fc388e6752dc8b")
        self.assertEqual(first_risk.xpath("preceding::h2[1]"), [risks])

    def test_cheek_article_has_distinct_headings_for_origin_selection_and_risks(self):
        body = article("buccal-fat-removal-facial-fullness-assessment")
        headings = set()
        for key in ("a3865c4c93bf87e782087c5c", "7f550dc7044e529b47d1e079", "8fce2b531060745b766bb24b"):
            paragraph = body.get_element_by_id("passage-" + key)
            candidates = paragraph.xpath("preceding::h2[not(ancestor::aside)][1]")
            self.assertTrue(candidates, f"Missing educational heading before {paragraph.get('id')}")
            heading = candidates[0]
            self.assertIn(body, heading.iterancestors())
            text = " ".join(heading.text_content().split())
            self.assertTrue(text)
            headings.add(text)
        self.assertEqual(len(headings), 3)

    def test_mesobotox_definition_is_consistent_outside_the_reviewed_answer(self):
        body = article("mesobotox-and-borderline-treatments")
        definition = body.get_element_by_id("passage-72667f5b4eebf99c7334c20e")
        answer = body.get_element_by_id("answer-mesobotox-vs-classic-botox")
        self.assertNotIn(answer, definition.iterancestors())
        text = " ".join(definition.text_content().split())
        self.assertNotIn("به مورد رقیق‌تر", text)
        for term in ("بوتولینوم توکسین", "مزوتراپی"):
            self.assertIn(term, text)
        home = pages.load_page(DIST / "index.html")
        path, = set(home.xpath('//meta[@name="guide-reader-resource"]/@content'))
        guide = html.document_fromstring(pages.local_json(DIST, path)["html"])
        for doc in (home, guide):
            self.assertTrue(any(" ".join(p.text_content().split()) == text for p in doc.xpath("//article//p")))
        for name in ("index.md", "llms-full.txt"):
            self.assertTrue(text in (DIST / name).read_text(encoding="utf-8"), name)

    def test_subsections_match_the_guide_passages_and_search_destinations(self):
        import json
        from tools.check_upgrade import search_data

        home = pages.load_page(DIST / 'index.html')
        name, = home.xpath('//meta[@name="guide-reader-resource"]/@content')
        deferred = html.document_fromstring(pages.local_json(DIST, name)['html'])
        search = {record['id']: record for record in search_data(DIST)['records']}
        md = (DIST / 'index.md').read_text(encoding='utf-8').splitlines()
        full = (DIST / 'llms-full.txt').read_text(encoding='utf-8').splitlines()
        buccal = 'buccal-fat-removal-facial-fullness-assessment'
        chin = 'submental-liposuction-for-fat-dominant-fullness'
        outlines = {
            buccal: ('buccal-origin', 'buccal-fit', 'buccal-risks'),
            chin: ('passage-aed40327e4e85b192951b69a',),
        }
        passages = {}
        with (DIST / 'clinical-passages.jsonl').open(encoding='utf-8') as stream:
            for line in stream:
                row = json.loads(line)
                if row['sourceUrl'].rsplit('/', 1)[-1] in outlines:
                    passages[row['htmlId']] = row
        for slug, headings in outlines.items():
            body = article(slug)
            for key in headings:
                with self.subTest(subsection=key):
                    heading = body.get_element_by_id(key)
                    self.assertEqual(heading.tag, 'h2')
                    title = " ".join(heading.text_content().split())
                    search_row = search[key]
                    self.assertEqual(search_row['href'], f'/{slug}#{key}')
                    # Short search labels quote the visible heading, avoiding unrelated
                    # hits on generic phrases. The exported heading remains complete.
                    self.assertEqual(search_row['level'], 5)
                    self.assertTrue(search_row['text'])
                    self.assertIn(search_row['text'], title)
                    self.assertIn('##### ' + title, md)
                    self.assertIn(title, full)
                    for doc in home, deferred:
                        peer = doc.get_element_by_id(key)
                        self.assertEqual((peer.tag, " ".join(peer.text_content().split())), ('h5', title))
                        parent = peer.xpath('preceding::h4[1]')[0]
                        self.assertEqual(" ".join(parent.text_content().split()), search_row['parents'][-1])
                    # Include a heading which was itself an addressable passage.
                    group = [heading] if key in passages else []
                    for sibling in heading.itersiblings():
                        if sibling.tag in ('h1', 'h2', 'h3', 'aside'):
                            break
                        if sibling.get('id') in passages:
                            group.append(sibling)
                    self.assertTrue(group, key)
                    for node in group:
                        row = passages[node.get('id')]
                        self.assertEqual(row['headingPath'][-2:], search_row['parents'][-1:] + [title])
                        self.assertEqual(row['text'], " ".join(node.text_content().split()))
                        if node is heading:
                            continue
                        for doc in home, deferred:
                            matches = doc.xpath('//article//p[normalize-space(.)=$text]', text=row['text'])
                            self.assertEqual(len(matches), 1, row['htmlId'])
                            self.assertEqual(matches[0].xpath('preceding::h5[1]/@id'), [key])
