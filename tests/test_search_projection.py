"""Independent decoding and format rejection; clinical ranking is tested in JS."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from tools.search_projection import decode_search, project_search


class SearchProjectionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads((Path(__file__).parent / 'fixtures/search_projection.json').read_text())

    def test_explicit_multilingual_fixture(self):
        self.assertEqual(decode_search(self.fixture['wire']), self.fixture['expected'])
        self.assertEqual(project_search(self.fixture['expected']), self.fixture['wire'])

    def test_invalid_dictionary_and_references(self):
        for field, value in [('anchorGroups', []), ('language', 'fa_IR'), ('records', []), ('schemaVersion', 3)]:
            data = deepcopy(self.fixture['wire']); data[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                decode_search(data)
        for route in ['//evil.invalid', '/?q=1', '/a/../', '/a\\b', '/#fragment', '/%2e%2e']:
            data = deepcopy(self.fixture['wire']); data['anchorGroups'][0][0] = route
            with self.subTest(route=route), self.assertRaises(ValueError):
                decode_search(data)
        for position, value in [(0, -1), (0, 99), (0, True), (0, 0), (1, ''), (2, 0), (2, True),
                                (3, [1]), (3, [99]), (3, ['0']), (4, 'en_US'), (5, {'alias': 'bad'})]:
            data = deepcopy(self.fixture['wire']); data['records'][1][position] = value
            with self.subTest(position=position, value=value), self.assertRaises(ValueError):
                decode_search(data)

    def test_new_fields_or_unrepresentable_destinations_are_not_silently_discarded(self):
        for change in ['top', 'record', 'href']:
            data = deepcopy(self.fixture['expected'])
            if change == 'top': data['newMeaning'] = 'preserve me'
            elif change == 'record': data['records'][0]['newMeaning'] = 'preserve me'
            else: data['anchors']['extra-anchor'] = '/elsewhere#different'
            with self.subTest(change=change), self.assertRaises(ValueError):
                project_search(data)


if __name__ == '__main__':
    unittest.main()
