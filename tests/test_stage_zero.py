"""Positive and negative cases for the semantic upgrade, on isolated inputs."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

from lxml import html
from rdflib import DCTERMS, Graph, Literal, RDF, URIRef, XSD

from tools import pages, semantic, strict_json
from tools.check_dist_dependencies import read_worker_literals
from tools.check_upgrade import role_bindings, preserve_roles, search_rows
from tools.encoded_variants import validate_bindings
from tools.precompress import compile_variants

ROOT = Path(__file__).resolve().parents[1]
SC = semantic.SC


class StageZeroTests(TestCase):
    def test_provider_loss_in_just_one_format(self):
        url = 'https://example.org/article'
        doc = html.document_fromstring('''
          <script type="application/ld+json">
          {"@context":"https://schema.org","@id":"#service","@type":"Service","provider":{"@id":"#doctor"}}
          </script>
          <div itemscope itemid="#service" itemtype="https://schema.org/Service">
            <span itemprop="provider" itemscope itemid="#doctor" itemtype="https://schema.org/Person"></span>
          </div>''')
        before = role_bindings(doc, url)
        self.assertEqual({row[0] for row in before}, {'md', 'ld'})
        element = doc.xpath('//span')[0]
        element.set('itemid', url + '#doctor')
        preserve_roles(before, role_bindings(doc, url), url)
        del element.attrib['itemprop']
        with self.assertRaisesRegex(ValueError, 'provider'):
            preserve_roles(before, role_bindings(doc, url), url)

    def test_search_ids_are_unambiguous(self):
        record = {'id': 'section', 'href': '/a', 'text': 'A'}
        self.assertEqual(search_rows({'records': [record]}), {'section': record})
        with self.assertRaisesRegex(ValueError, 'Duplicate search'):
            search_rows({'records': [record, dict(record, href='/b')]})

    def test_repeated_terms_and_non_json_numbers(self):
        self.assertEqual(strict_json.loads('[{"v":1},{"v":2}]'), [{'v': 1}, {'v': 2}])
        for raw in ('{"@id":"#a","@id":"#b"}', '{"v":Infinity}', '{"v":NaN}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                semantic.local_jsonld(raw, 'https://example.org/')

    def test_ambiguous_or_linked_manifest(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / 'dist'
            root.mkdir()
            path = root / 'integrity-manifest.json'
            def verify():
                run = subprocess.run([sys.executable, str(ROOT / 'tools/verify_dist.py'), str(root)],
                                     text=True, capture_output=True)
                return run.returncode, json.loads(run.stdout)
            path.write_text('{"algorithm":"sha256","files":{}}')
            self.assertEqual(verify()[0], 0)
            path.rename(base / 'external')
            path.symlink_to(base / 'external')
            self.assertIn('regular file', verify()[1]['error'])
            path.unlink()
            path.write_text('{"algorithm":"sha256","files":{},"files":{}}')
            self.assertIn('Duplicate', verify()[1]['error'])

    def test_valid_location_cannot_mask_an_invalid_online_channel(self):
        graph = Graph()
        service, channel, place = map(URIRef, ('urn:service', 'urn:channel', 'urn:location'))
        graph.add((service, SC.availableChannel, channel))
        graph.add((channel, SC.serviceLocation, place))
        graph.add((channel, SC.serviceUrl, URIRef('https://example.org/booking')))
        semantic.check_observations_and_channels(graph)
        for bad in (Literal('https://example.org'), URIRef('https:///path')):
            graph.set((channel, SC.serviceUrl, bad))
            with self.assertRaisesRegex(ValueError, 'serviceUrl'):
                semantic.check_observations_and_channels(graph)
        graph.remove((channel, SC.serviceUrl, None))
        graph.set((channel, SC.serviceLocation, Literal('urn:location')))
        with self.assertRaisesRegex(ValueError, 'serviceLocation'):
            semantic.check_observations_and_channels(graph)

    def test_verified_at_matches_observation_date(self):
        graph = Graph()
        node = URIRef('urn:observation')
        graph.add((node, RDF.type, SC.PropertyValue))
        graph.add((node, SC.propertyID, Literal('verifiedAt')))
        graph.add((node, DCTERMS.date, Literal('2024-02-29', datatype=XSD.date)))
        graph.add((node, SC.value, Literal('2024-02-29')))
        semantic.check_observations_and_channels(graph)
        for value in ('2023-02-29', '2024-02-28', '2030-99-99'):
            graph.set((node, SC.value, Literal(value)))
            with self.assertRaisesRegex(ValueError, 'verifiedAt'):
                semantic.check_observations_and_channels(graph)

    def test_mime_change_does_not_leave_dangling_encodings(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            worker = root / '_worker.js'
            (root / 'example.csv').write_bytes(b'id,value\n1,a\n')
            registry = {'/example.csv': {'mediaType': 'text/csv'}}
            worker.write_text('export default createMediaRangeWorker(' + json.dumps(registry) + ',{});')
            for mime, expected in [('text/csv', 2), ('text/plain', 0)]:
                worker.write_text(worker.read_text().replace('text/csv', mime))
                compile_variants(root)
                current, _ = read_worker_literals(worker.read_text())
                checked = validate_bindings(current, lambda p: (root / p.lstrip('/')).read_bytes())
                self.assertEqual(len(checked), expected)
                self.assertEqual(len(list((root / 'assets/encoded').glob('*.bin'))), expected)
