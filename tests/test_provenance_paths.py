import json
from pathlib import Path
import unittest

from tools.provenance_paths import PREFIX, subjects, updated

ROOT = Path(__file__).resolve().parents[1] / 'dist'


class ProvenancePaths(unittest.TestCase):
    def test_exact_registry(self):
        self.assertEqual(updated(ROOT), (ROOT / '_worker.js').read_text(encoding='utf-8'))
        paths = {'/provenance.jsonld/' + key for key in subjects(
            json.loads((ROOT / 'provenance.jsonld').read_bytes())['@graph'])}
        self.assertTrue(paths)
        aliases = {line.split()[0] for line in (ROOT / '_redirects').read_text().splitlines()
                   if line.strip() and not line.startswith('#')}
        self.assertFalse(paths & aliases)
        self.assertFalse(any((ROOT / path[1:]).exists() for path in paths))

    def test_subjects_only(self):
        items = [{'@id': PREFIX + 'passage-01', '@type': 'CreativeWork',
                  'about': {'@id': PREFIX + 'entity-intent/unknown'}},
                 {'@id': PREFIX + 'unrelated', '@type': 'Thing'},
                 {'@id': 'https://example.org/provenance.jsonld/passage-02', '@type': 'Thing'},
                 {'@context': {'alias': {'@id': PREFIX + 'passage-03', '@type': '@id'}}}]
        self.assertEqual(set(subjects(items)), {'passage-01'})
        for invalid in ('passage-01?x=1', 'entity-intent/../outside', 'passage-01#x'):
            with self.assertRaises(ValueError):
                list(subjects({'@id': PREFIX + invalid, '@type': 'Thing'}))
