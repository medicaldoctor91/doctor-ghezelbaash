"""Supplemental data must travel with the visible medical guidance it describes."""
import json
from pathlib import Path
import unittest

from lxml import html


class InlineAnswers(unittest.TestCase):
    def test_scoped_question_answer_pairs(self):
        for path in (Path(__file__).resolve().parents[1] / 'dist').glob('*.html'):
            doc = html.fromstring(path.read_text())
            seen = set()
            for script in doc.xpath('//script[@data-page-answers]'):
                with self.subTest(page=path.name):
                    self.assertEqual(script.get('type'), 'application/ld+json')
                    self.assertTrue(script.xpath('ancestor::main/descendant::article'))
                    block = script.getprevious()
                    self.assertIn('render-chunk', block.get('class', '').split())
                    ids = set(block.xpath('.//@itemid'))
                    items = json.loads(script.text)['@graph']
                    self.assertTrue(items)
                    for question in items:
                        answer = question['acceptedAnswer']
                        self.assertEqual(question['@type'], 'Question')
                        self.assertEqual(answer['@type'], 'Answer')
                        self.assertEqual(answer['parentItem']['@id'], question['@id'])
                        for node in (question, answer):
                            self.assertIn(node['@id'], ids)
                            self.assertNotIn(node['@id'], seen)
                            seen.add(node['@id'])
