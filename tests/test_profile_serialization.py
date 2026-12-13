"""Protect the two provider failures reproduced with small Google controls."""
from copy import deepcopy
import json
import unittest

from rdflib.compare import isomorphic
from tools.semantic import check_profile_serialization, local_jsonld

HOME = 'https://www.ghezelbaash.ir/'
PERSON = HOME + '#saeed-ghezelbash'
PAGE = HOME + 'webpage'


class ProfileSerialization(unittest.TestCase):
    def setUp(self):
        self.document = {
            '@context': {'@vocab': 'https://schema.org/',
                         'mainEntityOfPage': {'@id': 'https://schema.org/mainEntityOfPage', '@type': '@id'}},
            '@graph': [
                {'@id': PAGE, '@type': 'ProfilePage', 'name': 'دکتر سعید قزلباش',
                 'mainEntity': {'@id': PERSON}},
                {'@id': PERSON, '@type': 'Person', 'name': 'دکتر سعید قزلباش',
                 'mainEntityOfPage': PAGE},
            ]}

    def test_iri_coercion_preserves_the_cycle_in_rdf_without_recursive_objects(self):
        check_profile_serialization(self.document)
        cyclic = deepcopy(self.document)
        cyclic['@graph'][1]['mainEntityOfPage'] = {'@id': PAGE}
        left = local_jsonld(json.dumps(self.document), HOME)
        right = local_jsonld(json.dumps(cyclic), HOME)
        self.assertTrue(isomorphic(left, right))
        with self.assertRaisesRegex(ValueError, 'Cyclic JSON-LD object reference'):
            check_profile_serialization(cyclic)

    def test_implicit_uri_mapping_is_not_google_compatible(self):
        implicit = deepcopy(self.document)
        implicit['@context']['serviceUrl'] = {'@type': '@id'}
        with self.assertRaisesRegex(ValueError, 'Implicit URI context mapping serviceUrl'):
            check_profile_serialization(implicit)
        implicit['@context']['serviceUrl']['@id'] = 'https://schema.org/serviceUrl'
        check_profile_serialization(implicit)

    def test_nested_declarations_and_reordered_graphs_are_supported(self):
        reordered = deepcopy(self.document)
        reordered['@graph'].reverse()
        check_profile_serialization(reordered)
        nested = deepcopy(self.document)
        nested['@graph'][0]['mainEntity'] = nested['@graph'].pop()
        check_profile_serialization(nested)
        self.assertTrue(isomorphic(local_jsonld(json.dumps(nested), HOME),
                                   local_jsonld(json.dumps(self.document), HOME)))

    def test_shared_nonrecursive_references_are_valid(self):
        self.document['@graph'][0]['author'] = {'@id': PERSON}
        self.document['@graph'][0]['publisher'] = {'@id': PERSON}
        check_profile_serialization(self.document)
        self.document['@graph'][1]['subjectOf'] = {'@id': PAGE}
        with self.assertRaisesRegex(ValueError, 'Cyclic JSON-LD object reference'):
            check_profile_serialization(self.document)

    def test_reverse_image_edge_retains_rdf_and_typed_creator_without_recursion(self):
        image, media = HOME + 'image', HOME + 'media/portrait.jpg'
        forward = deepcopy(self.document)
        forward['@context']['image'] = {'@id':'https://schema.org/image','@type':'@id'}
        forward['@graph'][1]['image'] = [{'@id':image}, media]
        forward['@graph'].append({'@id':image,'@type':'ImageObject',
                                  'creator':{'@id':PERSON}})
        reverse = deepcopy(forward)
        reverse['@graph'][1]['image'] = [media]
        reverse['@graph'][2]['@reverse'] = {'image':{'@id':PERSON}}
        self.assertTrue(isomorphic(local_jsonld(json.dumps(forward),HOME),
                                   local_jsonld(json.dumps(reverse),HOME)))
        check_profile_serialization(reverse)
        with self.assertRaisesRegex(ValueError, 'Cyclic JSON-LD object reference'):
            check_profile_serialization(forward)

        # RDF equality alone cannot catch the provider's URI-as-name fallback.
        reverse['@context']['creator'] = {'@id':'https://schema.org/creator','@type':'@id'}
        string_creator = deepcopy(reverse)
        string_creator['@graph'][2]['creator'] = PERSON
        self.assertTrue(isomorphic(local_jsonld(json.dumps(reverse),HOME),
                                   local_jsonld(json.dumps(string_creator),HOME)))
        with self.assertRaisesRegex(ValueError, 'Creator must resolve to a typed object'):
            check_profile_serialization(string_creator)
