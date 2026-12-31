"""Check that only the table and fields described by Croissant get these routes."""
import json
from fnmatch import fnmatchcase
from pathlib import Path
import unittest
from urllib.parse import urlsplit

from rdflib import RDF, URIRef

from tools.semantic import local_jsonld

DIST = Path(__file__).resolve().parents[1] / "dist"
SITE = "https://www.ghezelbaash.ir"
DOCUMENT = "/croissant.json"
CR = "http://mlcommons.org/croissant/"


def rules():
    lines = (DIST / "_redirects").read_text(encoding="utf-8").splitlines()
    return [line.split() for line in lines if line.startswith("/")]


class TablePaths(unittest.TestCase):
    def test_only_declared_table_and_fields_resolve_to_the_descriptor(self):
        data = (DIST / DOCUMENT[1:]).read_text(encoding="utf-8")
        graph = local_jsonld(data, SITE + DOCUMENT)
        declared = {urlsplit(str(node)).path for kind in ("RecordSet", "Field")
                    for node in graph.subjects(RDF.type, URIRef(CR + kind))
                    if str(node).startswith(SITE + "/entity-facts")}
        self.assertIn("/entity-facts", declared)
        self.assertTrue(any(path.startswith("/entity-facts/") for path in declared))
        aliases = [(p, d, s) for p, d, s in rules()
                   if p == "/entity-facts" or p.startswith("/entity-facts/")]
        self.assertCountEqual(aliases, [(path, DOCUMENT, "303") for path in declared])
        routes = json.loads((DIST / "_routes.json").read_bytes())
        for path in declared:
            with self.subTest(path=path):
                included = any(fnmatchcase(path, rule) for rule in routes["include"])
                excluded = any(fnmatchcase(path, rule) for rule in routes["exclude"])
                self.assertFalse(included and not excluded, "Unexpected Worker interception")
                self.assertFalse((DIST / path[1:]).is_file())

    def test_unknown_columns_and_csv_paths_are_not_captured(self):
        redirects = rules()
        for path in ("/entity-facts/new-column", "/entity-facts/subject/not-a-column",
                     "/entity-facts-unknown", "/entity-facts.csv"):
            with self.subTest(path=path):
                self.assertFalse(any(fnmatchcase(path, p) for p, _, _ in redirects))
        self.assertFalse(any(d == DOCUMENT for p, d, _ in redirects
                             if p.startswith("/entity-facts.csv")))
