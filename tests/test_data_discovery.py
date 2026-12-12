"""Public links must resolve to the intended current and editorial resources."""
import json
from pathlib import Path
import re
import unittest

from tools.check_dist_dependencies import parse_headers, read_worker_literals
from tools.pages import ORIGIN

DIST = Path(__file__).resolve().parents[1] / "dist"


class DataDiscovery(unittest.TestCase):
    def test_links_in_both_indexes(self):
        links = json.loads((DIST / "linkset.json").read_bytes())["linkset"]
        home, = [entry for entry in links if entry["anchor"] == ORIGIN + "/"]
        guide = (DIST / "llms.txt").read_text(encoding="utf-8")
        for path, relation, mime in [
            ("graph.compact.jsonld", "describedby", "application/ld+json"),
            ("integrity-manifest.json", "describedby", "application/json"),
            ("editorial-answer-map.json", "related", "application/json"),
        ]:
            with self.subTest(path=path):
                url = ORIGIN + "/" + path
                self.assertTrue((DIST / path).is_file())
                self.assertEqual([link["type"] for link in home[relation] if link["href"] == url], [mime])
                self.assertIn("](" + url + ")", guide)
        migraine = re.search(r"^## Chronic migraine treatment\n(.*?)(?=^## |\Z)", guide, re.S | re.M)
        if migraine:
            self.assertNotIn("/enrichment/", migraine[1])

    def test_current_policy_and_editorial_mapping_are_served_as_metadata(self):
        headers, _ = parse_headers((DIST / "_headers").read_text(encoding="utf-8"))
        registry, policy = read_worker_literals((DIST / "_worker.js").read_text(encoding="utf-8"))
        for path, description in [("/doi-policy.json", "/dcat.ttl"),
                                  ("/editorial-answer-map.json", "/integrity-manifest.json")]:
            with self.subTest(path=path):
                self.assertIn(path, registry)
                self.assertIn(path, policy["pathHeaders"])
                self.assertIn("<" + ORIGIN + path + ">; rel=canonical", headers[path]["link"])
                self.assertIn("<" + description + ">; rel=describedby", headers[path]["link"])
                self.assertIn("noindex", headers[path]["x-robots-tag"])
                self.assertEqual(headers[path]["access-control-allow-origin"], "*")
